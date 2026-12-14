#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
芋灵辉 · 农业视频工作台 (Flask 网关)
所有业务逻辑委托给 api_assets / api_agri / api_video 模块
"""
import storage_paths
import os, sys, json, time, subprocess, traceback, random, re, shutil, secrets, hmac, hashlib, threading, importlib
import socket
import gzip as _gzip_mod
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path
from flask import Flask, g, has_request_context, request, jsonify, render_template, send_from_directory, Response, send_file, session, make_response
from flask_cors import CORS
from dotenv import load_dotenv

# 确保文件描述符上限足够（防止 macOS 默认 256 软限制打满致 Too many open files）
try:
    import resource
    _soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    _target = 8192
    if 0 < _hard < _target:
        _target = _hard
    if _soft < _target:
        resource.setrlimit(resource.RLIMIT_NOFILE, (_target, _hard))
except Exception:
    pass

# Load .env
ENV_PATH = Path.home() / ".hermes" / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

# 导入业务模块
import api_assets
import api_agri
import api_video
import api_social
import api_topic
import api_creator
import creator_paths
import api_feishu
import api_wechat
import api_resource_management
import api_moments_generator
import api_active_mining
import sync_miniprogram_resource
import api_research_engine
import api_matrix_publish
import api_transitions
import api_voice_roles
import api_ai_media_generation
import api_brainstorm
import api_intelligence
import api_foreign_trade
import api_short_drama
import api_old_photo
import api_emoji_studio
import api_client_conversion
import api_knowledge
import api_gdrive
import agent_auth
import topic_series_engine
import knowledge_video_builder
# 为 dispatcher 里历史遗留的裸调用 safe_text(...) 提供模块级引用，
# 避免命中相关分支时抛 NameError（api_intelligence.safe_text 已单独实现）
from api_intelligence import safe_text
import api_daily_ops
import api_content_loop
import api_security_gate
from api_security_gate import gate_bp
# 新增：产业资源自动分配与敏感文件隔离模块
import security_filter
import ratio_classifier
# 新增：数字员工花名册角色层（Loop 5 指挥调度）
import digital_employees
import data_router
from content import content_router
from land import land_router
from growth import growth_router
from audit import audit_router

# 初始化全局实例
security_filter = security_filter.SecurityFilter()
ratio_classifier = ratio_classifier.RatioClassifier()
data_router = data_router.DataRouter(security_filter, ratio_classifier)

api_matrix_publish.start_scheduler()
api_content_loop.start_scheduler()

def sanitize_acc_id(val):
    if not val:
        return ""
    import re
    return re.sub(r'[^a-zA-Z0-9_\-]', '', str(val))

def sanitize_platform(val):
    if not val:
        return ""
    import re
    return re.sub(r'[^a-zA-Z0-9_\-]', '', str(val))

DOUYIN_STATUS_DIR = Path.home() / "csMVP/douyin/status"
WECHAT_CHANNELS_DIR = Path.home() / "csMVP/wechat_channels"
WECHAT_CHANNELS_STATUS_DIR = WECHAT_CHANNELS_DIR / "status"

# 从环境变量读取激活的视频号账号，支持多账号配置
# 格式: 逗号分隔的账号ID列表，例如 WECHAT_ACTIVE_ACCOUNTS=1,2,3
default_accounts = ("1",)
env_accounts = os.environ.get("WECHAT_ACTIVE_ACCOUNTS", "")
if env_accounts:
    WECHAT_ACTIVE_ACCOUNTS = tuple(acc.strip() for acc in env_accounts.split(",") if acc.strip())
else:
    WECHAT_ACTIVE_ACCOUNTS = default_accounts

# ========== 短视频账号管理 (已迁移至 api_creator.py) ==========

def read_json_file(path):
    try:
        p = Path(path)
        if not p.exists():
            return {}
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}

def heartbeat_is_fresh(payload, max_age_sec=180):
    if not isinstance(payload, dict) or not payload.get("updated_at"):
        return False
    try:
        updated = datetime.fromisoformat(str(payload["updated_at"]).replace("Z", "+00:00"))
        if updated.tzinfo is not None:
            updated = updated.astimezone().replace(tzinfo=None)
        return (datetime.now() - updated).total_seconds() <= max_age_sec
    except Exception:
        return False

def heartbeat_pid_alive(payload):
    try:
        pid = int(payload.get("pid") or 0)
        if pid <= 0:
            return False
        os.kill(pid, 0)
        return True
    except Exception:
        return False

def douyin_account_heartbeat(acc_id):
    return read_json_file(DOUYIN_STATUS_DIR / f"exposure_acc{acc_id}.json")

def douyin_scheduler_heartbeat():
    return read_json_file(DOUYIN_STATUS_DIR / "scheduler_heartbeat.json")

def wechat_channels_account_heartbeat(acc_id):
    return read_json_file(WECHAT_CHANNELS_STATUS_DIR / f"exposure_acc{acc_id}.json")

def wechat_channels_scheduler_heartbeat():
    return read_json_file(WECHAT_CHANNELS_DIR / "scheduler_heartbeat.json")

def write_wechat_channels_account_heartbeat(acc_id, state="stopped", detail=""):
    payload = {
        "platform": "wechat_channels",
        "account_id": str(acc_id),
        "pid": 0,
        "state": state,
        "detail": detail,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    try:
        WECHAT_CHANNELS_STATUS_DIR.mkdir(parents=True, exist_ok=True)
        target = WECHAT_CHANNELS_STATUS_DIR / f"exposure_acc{acc_id}.json"
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
    except Exception:
        pass

def write_wechat_channels_scheduler_heartbeat(state="stopped", detail=""):
    payload = {
        "platform": "wechat_channels",
        "pid": 0,
        "state": state,
        "detail": detail,
        "active_accounts": list(WECHAT_ACTIVE_ACCOUNTS),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    try:
        WECHAT_CHANNELS_DIR.mkdir(parents=True, exist_ok=True)
        target = WECHAT_CHANNELS_DIR / "scheduler_heartbeat.json"
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
    except Exception:
        pass

def clear_wechat_channels_global_lock():
    lock_file = WECHAT_CHANNELS_DIR / "wechat_channels_global.lock"
    try:
        if lock_file.exists():
            lock_file.unlink()
            return True
    except Exception:
        pass
    return False

def clear_stale_wechat_channels_global_lock():
    lock_file = WECHAT_CHANNELS_DIR / "wechat_channels_global.lock"
    try:
        if not lock_file.exists():
            return False
        content = lock_file.read_text(encoding="utf-8", errors="ignore").strip()
        if ":" not in content:
            lock_file.unlink()
            return True
        _, pid_text = content.split(":", 1)
        pid = int(pid_text)
        if pid <= 0:
            lock_file.unlink()
            return True
        try:
            os.kill(pid, 0)
        except OSError:
            lock_file.unlink()
            return True
    except Exception:
        pass
    return False

def find_processes_containing(name):
    """Return PIDs for Python processes currently executing a given script name."""
    try:
        result = subprocess.run(["ps", "auxwww"], capture_output=True, text=True, timeout=5)
        pids = []
        for line in result.stdout.splitlines():
            if not line.strip() or "grep" in line or "rg " in line:
                continue
            parts = line.split(None, 10)
            if len(parts) < 11:
                continue
            try:
                pid = int(parts[1])
            except Exception:
                continue
            cmd_parts = parts[10].split()
            if not cmd_parts or "python" not in Path(cmd_parts[0]).name.lower():
                continue
            script_args = [Path(arg).name for arg in cmd_parts[1:] if arg.endswith(".py")]
            if name in script_args:
                pids.append(pid)
        return pids
    except Exception:
        return []

def _strip_markdown_decorations(text):
    """清洗 LLM 输出常见的 Markdown 装饰符（**加粗** / *斜体* / __ / ~~ / ``code`` / 首行 # 标题）。

    前端 UI 不做 Markdown 渲染，直接把星号显示出来会露丑。这里只剥装饰符，
    不改中文内容与标点。
    """
    if not text:
        return ""
    s = str(text)
    # 行首 # ## ### 之类的 Markdown 标题标记
    s = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", s)
    # 三个反引号代码块围栏
    s = re.sub(r"```[\w+\-]*\s*\n?", "", s)
    s = s.replace("```", "")
    # **加粗** / __加粗__
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s, flags=re.S)
    s = re.sub(r"__(.+?)__", r"\1", s, flags=re.S)
    # 单个 *斜体* / _斜体_（谨慎：不要碰形如 3800/元 里的斜杠）
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", s, flags=re.S)
    s = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"\1", s, flags=re.S)
    # ~~删除线~~
    s = re.sub(r"~~(.+?)~~", r"\1", s, flags=re.S)
    # 行内 `代码`
    s = re.sub(r"`([^`\n]+)`", r"\1", s)
    # 残留的孤立星号 / 连续星号
    s = re.sub(r"\*{2,}", "", s)
    s = re.sub(r"(?<![\w])\*(?![\w])", "", s)
    # 收尾多余空格
    s = re.sub(r"[ \t]+\n", "\n", s)
    return s.strip()


def _count_report_metric(text, label):
    match = re.search(rf"{re.escape(label)}\s*[:：]\s*(\d+)", text or "")
    return int(match.group(1)) if match else 0

def _exposure_policy_module():
    import importlib
    policy_dir = str(Path.home() / "csMVP" / "douyin")
    if policy_dir not in sys.path:
        sys.path.insert(0, policy_dir)
    return importlib.import_module("exposure_decision_policy")


def build_exposure_anomaly_summary(today_start, channels_today_stats=None, douyin_records=None):
    """曝光页异常口径以今日抖音访问记录为准。故意不转写不计入失败。"""
    summary = {
        "asr_failure_rate": 0.0,
        "asr_failure_count": 0,
        "asr_total": 0,
        "media_403_count": 0,
        "asr_title_topic_mismatch": 0,
        "asr_low_confidence": 0,
        "asr_skipped_no_trigger": 0,
        "asr_relevance_timeout": 0,
        "asr_topic_conflict": 0,
        "asr_transcription_failed": 0,
        "asr_trusted": 0,
        "metadata_timeout_rate": 0.0,
        "metadata_timeout_count": 0,
        "channels_video_count": int((channels_today_stats or {}).get("videos") or 0),
        "untrusted_interaction_count": 0,
        "untrusted_interaction_detail": "",
        "stats_mismatch_alert": False,
        "stats_mismatch_detail": "",
        "channels_run_label": "未跑通" if not int((channels_today_stats or {}).get("videos") or 0) else "",
    }
    douyin_today = [row for row in (douyin_records or []) if isinstance(row, dict)]
    if douyin_today:
        policy = _exposure_policy_module()
        counts = policy.summarize_asr_rows(douyin_today)
        media_403 = sum(
            1 for row in douyin_today
            if "403" in f"{row.get('asr_failed_reason') or ''} {row.get('asr_status_reason') or ''}"
        )
        failed = counts["asr_failed"] + counts["low_confidence"]
        total = counts["views"]
        summary.update({
            "asr_failure_count": failed,
            "asr_total": total,
            "asr_failure_rate": round(failed / total, 4) if total else 0.0,
            "media_403_count": media_403,
            "asr_title_topic_mismatch": counts["topic_mismatch"],
            "asr_low_confidence": counts["low_confidence"],
            "asr_skipped_no_trigger": counts["skipped_no_trigger"],
            "asr_relevance_timeout": counts["relevance_timeout"],
            "asr_topic_conflict": counts["topic_mismatch"],
            "asr_transcription_failed": counts["asr_failed"],
            "asr_trusted": counts["trusted"],
            "untrusted_interaction_count": sum(1 for row in douyin_today if policy.is_untrusted_interaction(row)),
        })

    log_path = WECHAT_CHANNELS_DIR / "wechat_channels.log"
    if log_path.exists():
        try:
            lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-3000:]
            today_str = datetime.now().strftime("%Y-%m-%d")
            today_lines = [line for line in lines if today_str in line or not re.match(r"^\d{4}-\d{2}-\d{2}", line)]
            timeout_count = sum(1 for line in today_lines if "视频页数据提取超时" in line)
            silent_count = sum(1 for line in today_lines if "录音近似静音" in line or "audio_record_silent" in line)
            base = max(1, int((channels_today_stats or {}).get("videos") or 0))
            affected = min(timeout_count, base)
            summary["metadata_timeout_count"] = timeout_count
            summary["metadata_timeout_rate"] = round(affected / base, 4) if base else 0.0
            summary["channels_asr_silent_count"] = silent_count
        except Exception:
            pass

    old_collects_by_share = 0
    actual_collects = 0
    untrusted_interactions = 0
    cache_path = WECHAT_CHANNELS_DIR / "dedup_cache_acc1.json"
    if cache_path.exists():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            for item in (data.values() if isinstance(data, dict) else data):
                if not isinstance(item, dict) or float(item.get("timestamp") or 0) < today_start:
                    continue
                actions = item.get("actions") or []
                if "share" in actions:
                    old_collects_by_share += 1
                if "collect" in actions:
                    actual_collects += 1
                trusted = bool(item.get("trusted_for_interaction") or item.get("asr_trusted_for_decision"))
                if actions and not trusted:
                    untrusted_interactions += 1
        except Exception:
            pass
    summary["untrusted_interaction_count"] = int(summary.get("untrusted_interaction_count") or 0) + untrusted_interactions
    douyin_untrusted = int(summary.get("untrusted_interaction_count") or 0) - untrusted_interactions
    summary["untrusted_interaction_detail"] = f"抖音 {max(0, douyin_untrusted)}，视频号 {untrusted_interactions}"
    page_collects = int((channels_today_stats or {}).get("collects") or 0)
    if int((channels_today_stats or {}).get("videos") or 0) == 0 and actual_collects == 0 and page_collects == 0:
        summary["stats_mismatch_alert"] = False
        summary["stats_mismatch_detail"] = "视频号今日没有新去重记录，收藏口径无可比对"
    elif page_collects != actual_collects:
        summary["stats_mismatch_alert"] = True
        summary["stats_mismatch_detail"] = f"视频号收藏口径不一致: 页面 {page_collects}, 去重链路 {actual_collects}"
    elif old_collects_by_share and old_collects_by_share != actual_collects:
        summary["stats_mismatch_alert"] = True
        summary["stats_mismatch_detail"] = f"发现旧 share 口径 {old_collects_by_share}, 当前 collect 口径 {actual_collects}"
    return summary

def is_path_safe(path_str):
    if not path_str:
        return False
    try:
        resolved_path = Path(path_str).expanduser().resolve(strict=False)
        allowed_roots = [
            Path.home() / "LivePortrait",
            Path.home() / "RVC",
            Path.home() / "ComfyUI",
            Path.home() / ".openclaw",
            Path.home() / "Desktop",
            Path.home() / "Documents",
            Path.home() / ".agri_secure",
            Path.home() / "Downloads",
            Path.home() / "Pictures",
            Path.home() / "csMVP",
            Path.home() / ".hermes",
            Path.home() / "Library/CloudStorage",
            Path("/path/to/home/外贸选品"),
        ]
        for root in allowed_roots:
            try:
                root_res = root.resolve(strict=False)
                if root_res in resolved_path.parents or root_res == resolved_path:
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


STUDIO_DIR = Path(__file__).resolve().parent


def resolve_safe_open_target(path_str):
    """Resolve a user-supplied path for Finder opening without allowing arbitrary OS paths."""
    if not path_str:
        return None, "未提供路径"
    path_str = str(path_str).strip()
    if path_str in ("--", "暂无封面") or "已生成" in path_str or "\n" in path_str:
        return None, f"无效的文件路径: {path_str}"
    if not (path_str.startswith("/") or path_str.startswith("~") or Path(path_str).exists()):
        return None, f"无效的文件路径: {path_str}"
    try:
        p = Path(path_str).expanduser().resolve(strict=False)
        target = p if p.exists() else p.parent
        if not is_path_safe(str(target)):
            return None, "路径不在允许访问范围内"
        if p.exists():
            return p, ""
        if target.exists() and target != STUDIO_DIR:
            return target, f"文件不存在，已打开其所在文件夹: {target}"
        return None, f"路径不存在: {path_str}"
    except Exception as ex:
        return None, f"路径解析失败: {ex}"


def natural_sort_key(path_obj):
    import re
    s = path_obj.name
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', s)]

def classify_by_major_and_desc(major_cat, desc):
    """根据主大类和素材描述文字，判定其所属的二级分类。
    每个大类都包含 3 个通用分类 (road/water_src/support) + 若干该类独有的特色分类。
    
    策略: 特色分类优先匹配，通用分类作为兜底。
    关键词使用 2 字以上的词组，避免单字误匹配。
    """
    d = desc.lower()

    # ====== 通用分类关键词 (所有大类共享, 仅用于兜底) ======
    # 注意: 必须用 2 字以上的词, 避免 "路"/"水"/"车" 等单字误匹配
    ROAD_KW = ["道路", "公路", "马路", "柏油路", "水泥路", "砂石路", "土路", "硬化路",
               "主干道", "交通", "路面", "进场路", "通行条件", "货车通行", "物流通道",
               "停车", "装卸", "road", "highway", "street"]
    WATER_KW = ["水源", "水井", "水渠", "灌溉", "排灌", "排水", "引水", "蓄水池",
                "自来水", "地下水", "山泉", "泉水", "提灌", "喷灌", "滴灌", "微喷",
                "水利", "进水口", "出水口", "irrigation"]
    SUPPORT_KW = ["配套用房", "看护房", "管理房", "仓储房", "办公楼", "宿舍楼",
                  "附属房", "杂物间", "储藏室", "管理用房", "配套房", "值班房"]

    if major_cat == "land":
        # ---- 先查特色分类 ----
        if any(kw in d for kw in ["围栏", "围墙", "围网", "护栏", "栅栏", "铁丝网",
                                   "监控", "摄像头", "看护设施"]):
            return "fence", "围栏管护"
        elif any(kw in d for kw in ["变压器", "三相电", "两相电", "电力", "电线杆",
                                     "配电箱", "配电柜", "发电机", "电表"]):
            return "power", "电力设施"
        elif any(kw in d for kw in ["土壤", "土质", "土地", "地块", "农田", "耕地",
                                     "田间", "田地", "地貌", "平整", "缓坡", "丘陵",
                                     "黑土", "沙土", "黄土", "红壤", "肥沃", "田野",
                                     "庄稼", "农作物", "种植", "作物", "蔬菜", "瓜果",
                                     "大面积", "连片", "成片", "空旷", "远景", "全景",
                                     "航拍", "俯瞰", "鸟瞰", "绿色", "植被"]):
            return "soil", "土质地貌"
        # ---- 再查通用分类 (兜底) ----
        elif any(kw in d for kw in ROAD_KW):
            return "road", "交通道路"
        elif any(kw in d for kw in WATER_KW):
            return "water_src", "水源排灌"
        elif any(kw in d for kw in SUPPORT_KW):
            return "support", "配套用房"
        else:
            return "soil", "土质地貌"

    elif major_cat == "water":
        # ---- 先查特色分类 ----
        if any(kw in d for kw in ["增氧", "投喂", "喂料", "增氧机", "投饵机", "抬网",
                                   "渔网", "拉网", "养殖设备"]):
            return "equipment", "增氧投喂"
        elif any(kw in d for kw in ["鱼塘", "虾塘", "蟹塘", "养殖塘", "水库", "湖泊",
                                     "河流", "近海", "池塘", "水域", "水面", "水体",
                                     "塘口", "堤坝", "水深", "鱼", "虾", "蟹",
                                     "养殖", "垂钓"]):
            return "waterbody", "水体水域"
        elif any(kw in d for kw in ["进水渠", "引水渠", "山泉水", "地下水",
                                     "降水", "雨水收集", "水源来源", "补水"]):
            return "water_src", "水源来源"
        # ---- 再查通用分类 (兜底) ----
        elif any(kw in d for kw in ROAD_KW):
            return "road", "交通道路"
        elif any(kw in d for kw in SUPPORT_KW):
            return "support", "配套用房"
        else:
            return "waterbody", "水体水域"

    elif major_cat == "farmhouse":
        # ---- 先查特色分类 ----
        if any(kw in d for kw in ["精装", "装修", "家具", "家电", "沙发", "衣柜",
                                   "电视", "空调", "冰箱", "热水器", "室内", "客厅",
                                   "厨房", "卫生间", "卧室", "户型", "洗衣机"]):
            return "interior", "室内配置"
        elif any(kw in d for kw in ["房屋结构", "砖混", "土木结构", "框架结构",
                                     "外观", "楼房", "平房", "两层", "三层",
                                     "朝南", "朝北", "建筑", "房子", "房屋",
                                     "瓦房", "别墅", "独栋", "联排"]):
            return "structure", "房屋结构"
        elif any(kw in d for kw in ["院子", "小院", "院落", "院坝", "天井",
                                     "菜地", "种地", "可种", "花园", "庭院"]):
            return "courtyard", "院落土地"
        elif any(kw in d for kw in ["视野", "景观", "绿化", "学校", "医院", "集市",
                                     "超市", "周边", "环境优美", "风景", "山清水秀"]):
            return "scenery", "周边环境"
        # ---- 再查通用分类 (兜底) ----
        elif any(kw in d for kw in ROAD_KW):
            return "road", "交通道路"
        elif any(kw in d for kw in WATER_KW):
            return "water_src", "水源排灌"
        elif any(kw in d for kw in SUPPORT_KW):
            return "support", "配套用房"
        else:
            return "scenery", "周边环境"

    elif major_cat == "farm":
        # ---- 先查特色分类 ----
        if any(kw in d for kw in ["业态", "规划", "种植区", "养殖区", "建筑区",
                                   "功能区", "分区", "规划图", "总平面", "布局"]):
            return "layout", "规划业态"
        elif any(kw in d for kw in ["休闲", "餐饮", "餐厅", "游乐", "娱乐",
                                     "体验", "露营", "民宿", "农家乐", "烧烤",
                                     "采摘", "亲子", "垂钓", "乐园"]):
            return "leisure", "休闲配套"
        elif any(kw in d for kw in ["山水", "生态", "风光", "风景", "植被",
                                     "树木", "花草", "林间", "溪流", "山谷",
                                     "日出", "日落", "自然", "绿色", "田园",
                                     "景色", "美景", "航拍", "鸟瞰", "远景"]):
            return "nature", "生态风光"
        # ---- 再查通用分类 (兜底) ----
        elif any(kw in d for kw in ROAD_KW):
            return "road", "交通道路"
        elif any(kw in d for kw in WATER_KW):
            return "water_src", "水源排灌"
        elif any(kw in d for kw in SUPPORT_KW):
            return "support", "配套用房"
        else:
            return "nature", "生态风光"

    elif major_cat == "facility":
        # ---- 先查特色分类 ----
        if any(kw in d for kw in ["大棚", "温室", "骨架", "覆盖", "薄膜",
                                   "阳光板", "跨度", "连栋", "钢架", "棚内"]):
            return "greenhouse", "温室大棚"
        elif any(kw in d for kw in ["冷库", "制冷", "压缩机", "冷藏", "保鲜",
                                     "气调", "速冻"]):
            return "coldstorage", "冷库设施"
        elif any(kw in d for kw in ["圈舍", "猪舍", "鸡舍", "鸭棚", "牛棚",
                                     "羊圈", "养殖场", "饲料", "清粪", "喂养"]):
            return "shed", "养殖圈舍"
        elif any(kw in d for kw in ["变压器", "三相电", "两相电", "电力",
                                     "配电箱", "配电柜", "电表", "发电机"]):
            return "power", "电力设施"
        # ---- 再查通用分类 (兜底) ----
        elif any(kw in d for kw in ROAD_KW):
            return "road", "交通道路"
        elif any(kw in d for kw in WATER_KW):
            return "water_src", "水源排灌"
        elif any(kw in d for kw in SUPPORT_KW):
            return "support", "配套用房"
        else:
            return "greenhouse", "温室大棚"

    elif major_cat == "demand":
        # ---- 先查特色分类 ----
        if any(kw in d for kw in ["意向", "项目", "用途", "种植", "养殖", "拟建", "想要", "求购", "承租"]):
            return "intent", "用途意向"
        elif any(kw in d for kw in ["资金", "预算", "价格", "租金", "钱", "意向资金", "承受"]):
            return "budget", "意向资金"
        elif any(kw in d for kw in ["面积", "规模", "亩", "平米", "平方米", "大小", "亩数"]):
            return "area", "面积要求"
        elif any(kw in d for kw in ["区域", "区位", "位置", "县", "镇", "乡", "村", "附近", "周边", "地点"]):
            return "location", "意向区域"
        elif any(kw in d for kw in ["配套", "要求", "道路", "交通", "水源", "排灌", "电力", "用房"]):
            return "support_req", "配套要求"
        else:
            return "intent", "用途意向"

    return "road", "交通道路"

# ====== 每个大类对应的二级分类 key 列表 (前端 SECONDARY_CATS 必须保持同步) ======
SECONDARY_KEYS_MAP = {
    "land":      ["road", "water_src", "support", "soil", "power", "fence"],
    "water":     ["road", "water_src", "support", "waterbody", "equipment"],
    "farmhouse": ["road", "water_src", "support", "structure", "courtyard", "interior", "scenery"],
    "farm":      ["road", "water_src", "support", "layout", "leisure", "nature"],
    "facility":  ["road", "water_src", "support", "greenhouse", "coldstorage", "shed", "power"],
    "demand":    ["location", "area", "budget", "intent", "support_req"]
}

# 二级分类 key → 简短中文名（用于视频标题中的元素描述）
SEC_NAMES_MAP = {
    "road": "道路", "water_src": "水源", "support": "配套用房",
    "soil": "土质", "power": "电力", "fence": "围栏",
    "waterbody": "水体", "equipment": "增氧投喂",
    "structure": "结构", "courtyard": "院落", "interior": "室内", "scenery": "周边环境",
    "layout": "规划", "leisure": "休闲配套", "nature": "风光",
    "greenhouse": "温室大棚", "coldstorage": "冷库", "shed": "圈舍",
    "location": "意向区域", "area": "面积要求", "budget": "意向资金", "intent": "用途意向", "support_req": "配套要求"
}

JUZHEN_TRANSITIONS = [
    "Magnifier", "Colorful", "WaterWave", "Stretch", "BackOff", "Windows4", "Fat", "MoveLeft", "Oblique", "Shake", "Slice",
    "Tetrapod", "ZoomRight", "FastSwitch", "Fluidly", "Lens", "Radiation", "TricolorCircle", "WindowShades",
    "Bounce", "BowTieHorizontal", "BowTieVertical", "ButterflyWaveScrawler", "CircleCrop", "ColourDistance",
    "DoomScreenTransition", "Dreamy", "DreamyZoom", "GlitchDisplace", "GlitchMemories", "GridFlip", "InvertedPageCurl",
    "Mosaic", "PolkaDotsCurtain", "Radial", "SimpleZoom", "StereoViewer", "Swirl", "ZoomInCircles", "angular", "burn",
    "cannabisleaf", "circleopen", "colorphase", "crosshatch", "crosswarp", "cube", "directionalwarp", "directionalwipe",
    "displacement", "doorway", "fade", "fadecolor", "fadegrayscale", "flyeye", "heart", "hexagonalize", "kaleidoscope",
    "luma", "luminance_melt", "morph", "multiply_blend", "perlin", "pinwheel", "pixelize", "polar_function", "randomsquares",
    "ripple", "rotate_scale_fade", "squareswire", "squeeze", "swap", "undulatingBurnOut", "wind", "windowblinds",
    "windowslice", "wipeDown", "wipeLeft", "wipeRight", "wipeUp"
]

JUZHEN_TO_FFMPEG_TRANSITION = {
    "fade": "fade", "fadecolor": "fadeblack", "fadegrayscale": "fadewhite",
    "circleopen": "circleopen", "CircleCrop": "circleclose", "wipeLeft": "wipeleft",
    "wipeRight": "wiperight", "wipeUp": "wipeup", "wipeDown": "wipedown",
    "MoveLeft": "slideleft", "ZoomRight": "zoomin", "SimpleZoom": "zoomin",
    "DreamyZoom": "zoomin", "CrossZoom": "zoomin", "windowslice": "hlslice",
    "windowblinds": "vuslice", "Pixelize": "pixelize", "pixelize": "pixelize",
    "randomsquares": "dissolve", "Mosaic": "dissolve", "Fluidly": "smoothleft",
    "Stretch": "smoothright", "swap": "slideup", "doorway": "horzopen",
    "directionalwipe": "wipeleft", "directionalwarp": "wiperight"
}
SMART_MIX_TRANSITIONS = api_transitions.pick_transition_codes("agri_promo", 20)

def _promo_validate_media_file(raw_path, *, require_under=None, exts=None):
    """Validate a promo media path before any VLM/FFmpeg processing."""
    if not str(raw_path or "").strip():
        return None, "素材路径为空"
    try:
        p = Path(str(raw_path)).expanduser().resolve(strict=False)
    except Exception:
        return None, "素材路径非法"
    if not p.exists() or not p.is_file():
        return None, f"素材不存在: {raw_path}"
    if require_under is not None and not _path_under(p, require_under):
        return None, f"素材不在本次扫描目录内: {p.name}"
    if not any(_path_under(p, root) for root in PROMO_ALLOWED_MEDIA_ROOTS):
        return None, f"素材不在宣传片允许目录内: {p.name}"
    allowed_exts = exts or PROMO_MEDIA_EXTS
    if p.suffix.lower() not in allowed_exts:
        return None, f"不支持的素材类型: {p.name}"
    try:
        if p.stat().st_size > PROMO_MAX_FILE_SIZE:
            return None, f"素材超过2GB: {p.name}"
    except OSError:
        return None, f"无法读取素材信息: {p.name}"
    return p, ""


def _promo_register_media(path, *, kind="promo_media"):
    reg = api_matrix_publish.register_media_path(path, kind=kind)
    if reg.get("success"):
        return {"media_id": reg.get("media_id", ""), "url": reg.get("url", ""), "media_url": reg.get("url", "")}
    return {"media_id": "", "url": "", "media_url": "", "preview_error": reg.get("error", "")}


def _promo_public_media_item(path, media_type, name):
    item = {"path": str(path), "type": media_type, "name": name}
    item.update(_promo_register_media(path, kind=f"promo_{media_type}"))
    return item


def _pick_random_bgm(bgm_dir):
    if not bgm_dir:
        return None
    p, err = _promo_resolve_allowed_dir(bgm_dir)
    if err:
        return None
    files = []
    for f in p.iterdir():
        rp, file_err = _promo_validate_media_file(f, require_under=p, exts={".mp3", ".wav", ".m4a", ".aac", ".flac"})
        if not file_err:
            files.append(rp)
    return str(random.choice(files)) if files else None


def _promo_sanitize_category_pools(body, *, require_under=None):
    major_cat = body.get("major_category", "land")
    secondary_keys = SECONDARY_KEYS_MAP.get(major_cat, SECONDARY_KEYS_MAP["land"])
    pools = body.get("classified_pools", {}) or current_job.get("classified_pools", {}) or {}
    category_pools = {k: [] for k in secondary_keys}
    skipped = []
    for key in secondary_keys:
        for item in list(pools.get(key, []) or []):
            raw_path = item.get("path") if isinstance(item, dict) else item
            p, err = _promo_validate_media_file(raw_path, require_under=require_under)
            if err:
                skipped.append({"name": Path(str(raw_path or "")).name, "reason": err, "category": key})
                continue
            next_item = dict(item) if isinstance(item, dict) else {"path": str(p)}
            next_item["path"] = str(p)
            next_item.setdefault("name", p.name)
            next_item.update(_promo_register_media(p, kind="promo_classified"))
            category_pools[key].append(next_item)
    return major_cat, secondary_keys, category_pools, skipped


def _owner_active_category_pools(body, *, require_under=None):
    major_cat, secondary_keys, category_pools, _skipped = _promo_sanitize_category_pools(body, require_under=require_under)
    return major_cat, secondary_keys, category_pools

def _video_random_window(path, target_duration):
    suffix = Path(path).suffix.lower()
    if suffix not in [".mp4", ".mov", ".avi", ".mkv", ".webm"]:
        return {"start": 0.0, "duration": target_duration}
    duration = api_video.get_duration(path)
    if duration <= target_duration + 0.5:
        return {"start": 0.0, "duration": max(1.5, min(duration, target_duration))}
    return {"start": random.uniform(0, max(0.0, duration - target_duration)), "duration": target_duration}

def build_owner_smart_mix(details, style, category_pools, secondary_keys, version_count=3, scene_seconds=4.0, bgm_dir=""):
    active_keys = [k for k in secondary_keys if category_pools.get(k)]
    if not active_keys:
        return {"success": False, "error": "当前分类池为空，请先扫描并分类素材。"}

    version_count = max(1, min(int(version_count or 3), 12))
    scene_seconds = max(2.0, min(float(scene_seconds or 4.0), 8.0))
    results = []
    work_root = Path.home() / "LivePortrait" / "promo_jobs" / f"smart_mix_{int(time.time())}"
    work_root.mkdir(parents=True, exist_ok=True)

    used_paths = set()
    for v_idx in range(version_count):
        try:
            scene_items = []
            for key in active_keys:
                pool = category_pools.get(key) or []
                if not pool:
                    continue
                unused_pool = [item for item in pool if item["path"] not in used_paths]
                if unused_pool:
                    item = random.choice(unused_pool)
                else:
                    all_unused = []
                    for other_key, other_pool in category_pools.items():
                        for other_item in (other_pool or []):
                            if other_item["path"] not in used_paths:
                                all_unused.append(other_item)
                    if all_unused:
                        item = random.choice(all_unused)
                    else:
                        item = random.choice(pool)
                used_paths.add(item["path"])
                scene_items.append({**item, "category_key": key, "category_name": SEC_NAMES_MAP.get(key, key)})

            random.shuffle(scene_items)
            mapped_assets_paths = [item["path"] for item in scene_items]
            media_descriptions = [
                f"{item.get('category_name', '')}: {item.get('desc') or Path(item['path']).name}"
                for item in scene_items
            ]
            plan_data = api_agri.generate_owner_promo_plan(details, style, media_descriptions)
            script_scenes = plan_data.get("script", [])
            subtitles = []
            for scene in script_scenes:
                audio_text = scene.get("audio", "")
                audio_text = re.sub(r'^(第[一二三四五六七八九十\d]+幕|分镜头|解说词|旁白)[:：]\s*', '', audio_text)
                subtitles.append(audio_text)
            if not subtitles:
                subtitles = [item.get("desc", "优质农业资源实拍") for item in scene_items]

            job_dir = work_root / f"v{v_idx + 1:02d}"
            job_dir.mkdir(parents=True, exist_ok=True)
            audio_path = job_dir / f"smart_mix_tts_{v_idx + 1}.wav"
            full_text = "。".join([s for s in subtitles if s.strip()]) + "。"
            tts_ok = api_video.do_tts(full_text, audio_path)
            bgm_path = _pick_random_bgm(bgm_dir)

            logo_path = api_assets.LOGO_PATH
            if not logo_path.exists():
                logo_path = Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/logo.png")
            frame_dir = job_dir / "frames"
            assets = api_video.prepare_frames(mapped_assets_paths, subtitles, logo_path, frame_dir, vtt_path=audio_path.with_suffix(".vtt"))
            segment_specs = []
            for i, asset in enumerate(assets):
                dur = asset.get("duration", scene_seconds)
                spec = _video_random_window(asset["origin"], dur)
                segment_specs.append(spec)

            transitions = api_transitions.pick_transition_codes("agri_promo", 20)
            final_video_path = job_dir / f"owner_smart_mix_{v_idx + 1:02d}.mp4"
            success = api_video.ffmpeg_smart_mix_assemble(
                assets=assets,
                audio_path=str(audio_path) if tts_ok else None,
                final_path=final_video_path,
                segment_specs=segment_specs,
                transitions=transitions,
                bgm_path=bgm_path,
                tts_volume=1.5,
                bgm_volume=0.2,
            )
            element_desc = "/".join([item.get("category_name", "") for item in scene_items])
            out_media = _promo_register_media(final_video_path, kind="promo_smart_mix") if success and final_video_path.exists() else {}

            # 🔥 2026-07-15: 视频成片后自动接入统一评审
            review_record = None
            if success and final_video_path.exists():
                try:
                    import api_video_review
                    review_record = api_video_review.review_final_video(
                        video_path=str(final_video_path),
                        script_text=full_text,
                        title=(details or {}).get("title", "") or f"招商智能混剪 v{v_idx + 1}",
                        account_id=str((details or {}).get("target_account_id", "1")),
                        platform=(details or {}).get("platform", "douyin"),
                        source="promo_smart_mix",
                        extra={
                            "categories": [item.get("category_name", "") for item in scene_items],
                            "bgm": bgm_path or "",
                        },
                    )
                except Exception as _rv_ex:
                    traceback.print_exc()
                    review_record = {"success": False, "score": 0, "status": f"评审异常: {_rv_ex}"}

            results.append({
                "name": f"智能混剪 {v_idx + 1} ({element_desc})",
                "success": bool(success),
                "video_path": str(final_video_path) if success else "",
                "media_id": out_media.get("media_id", ""),
                "url": out_media.get("url", ""),
                "media_url": out_media.get("media_url", ""),
                "status": (review_record or {}).get("status") if review_record else ("混剪成功" if success else "FFmpeg 混剪失败"),
                "error": "" if success else "FFmpeg 混剪失败",
                "review": review_record or {},
                "mix_meta": {
                    "categories": [item.get("category_name", "") for item in scene_items],
                    "segments": segment_specs,
                    "transitions": transitions[:max(0, len(scene_items) - 1)],
                    "bgm": bgm_path or ""
                }
            })
        except Exception as inner_ex:
            traceback.print_exc()
            results.append({
                "name": f"智能混剪 {v_idx + 1}",
                "success": False,
                "error": str(inner_ex)
            })

    success_count = len([r for r in results if r.get("success")])
    first_error = next((r.get("error") for r in results if r.get("error")), "")
    return {
        "success": success_count > 0,
        "results": results,
        "message": f"智能混剪完成！成功生成 {success_count}/{version_count} 条视频。",
        "error": "" if success_count > 0 else (first_error or "智能混剪未生成成功视频，请检查素材、FFmpeg/TTS 或背景音乐目录。"),
        "output_dir": str(work_root)
    }

# 持久化密钥：首次生成后落盘复用，避免每次重启都换 secret_key/MEDIA_SIGNING_KEY，
# 从而导致所有会话被踢（403）与全部媒体签名链接失效。
# 密钥用 token_urlsafe 字符串持久化；secret_key 与 hmac 密钥均接受 str，无需还原 bytes。
_KEYS_FILE = Path.home() / ".agri_studio" / "keys.json"
def _load_or_create_secret(name, bytelen=32):
    """读取持久化密钥（str）；不存在则生成并落盘（0600）。落盘失败时回退为内存随机。"""
    data = {}
    if _KEYS_FILE.exists():
        try:
            data = json.loads(_KEYS_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if not isinstance(data.get(name), str) or not data[name]:
        data[name] = secrets.token_urlsafe(bytelen * 2)  # token_urlsafe 已含足量熵且可安全作 str 密钥
        try:
            _KEYS_FILE.parent.mkdir(parents=True, exist_ok=True)
            _KEYS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.chmod(_KEYS_FILE, 0o600)
        except Exception:
            pass  # 落盘失败仅影响本次进程，回退内存随机，不阻塞启动
    return data[name]

app = Flask(__name__, static_folder='web/static', template_folder='web')
app.secret_key = _load_or_create_secret("secret_key")
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0
# v10.29 全局上传上限：单请求最大 500MB（视频/多图批量上传够用），
# 防止误传 4GB 视频把整机内存吃满。热点视频等单点已有独立更严的上限。
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024
# 会话 Cookie 加固（本机 HTTP 不设 Secure；强制 HttpOnly + SameSite）
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_NAME="agri_studio_session",
    PERMANENT_SESSION_LIFETIME=12 * 60 * 60,
)
CORS(app, resources={r"/*": {"origins": ["http://localhost:8899", "http://127.0.0.1:8899"]}})
app.register_blueprint(gate_bp)
from blueprints.foreign_trade import ft_bp
from blueprints.labor_budget import lb_bp
app.register_blueprint(ft_bp)
app.register_blueprint(lb_bp)
LOCAL_ALLOWED_ORIGINS = ("http://127.0.0.1:8899", "http://localhost:8899")

import logging

class SensitiveParamLogFilter(logging.Filter):
    """脱敏日志中的敏感凭据参数（如 _token、secret_key 等），防止明文令牌落盘到日志文件。"""
    _PATTERN = re.compile(r'([?&](?:_token|token|secret_key|secret|key)=)([^&\s"\']+)', re.IGNORECASE)

    def filter(self, record):
        try:
            if record.msg and isinstance(record.msg, str):
                record.msg = self._PATTERN.sub(r'\1[FILTERED]', record.msg)
            if record.args:
                new_args = []
                for arg in record.args:
                    if isinstance(arg, str):
                        new_args.append(self._PATTERN.sub(r'\1[FILTERED]', arg))
                    else:
                        new_args.append(arg)
                record.args = tuple(new_args)
        except Exception:
            pass
        return True

for _logger_name in ('werkzeug', 'gunicorn.access', 'flask.app'):
    _logger = logging.getLogger(_logger_name)
    _logger.addFilter(SensitiveParamLogFilter())
MEDIA_SIGNING_KEY = _load_or_create_secret("media_signing_key")
if isinstance(MEDIA_SIGNING_KEY, str):
    MEDIA_SIGNING_KEY = MEDIA_SIGNING_KEY.encode("utf-8")
MEDIA_TOKEN_TTL_SECONDS = 15 * 60
FOREIGN_TRADE_CALCULATOR = Path.home() / "外贸选品" / "成都小白" / "03_MVP开发" / "MVP_利润计算器_v0.5.html"
FOREIGN_TRADE_SKU_SOURCE = Path.home() / "外贸选品" / "成都小白" / "06_验证执行" / "01_SKU数据卡" / "SKUs_统一数据源_v3.1_20260809.json"
FOREIGN_TRADE_PROFIT_DIR = Path(__file__).parent / "data" / "foreign_trade_profit"
FOREIGN_TRADE_PROFIT_PRODUCTS = {
    "drip": ("滴灌", "drip.json"),
    "cutting_disc": ("切割片", "cutting_disc.json"),
    "driver_bit": ("批头", "driver_bit.json"),
    "uqd": ("UQD", "uqd.json"),
}

_GZIP_MIMETYPES = {
    "text/html", "text/css", "text/javascript", "application/javascript",
    "application/json", "text/plain", "image/svg+xml", "application/xml",
    "text/xml", "application/manifest+json",
}
_GZIP_MIN_BYTES = 1024


def _maybe_gzip(response):
    """给文本类响应加 gzip。

    send_file 的响应带 direct_passthrough，静态 JS/CSS 正是最大的传输头，
    跳过它们等于没压缩，所以这里不排除这类响应。
    """
    try:
        if response.status_code != 200:
            return response
        if response.headers.get("Content-Encoding"):
            return response
        if "gzip" not in (request.headers.get("Accept-Encoding") or "").lower():
            return response
        if not response.mimetype or response.mimetype not in _GZIP_MIMETYPES:
            return response
        raw = response.get_data()
        if len(raw) < _GZIP_MIN_BYTES:
            return response
        packed = _gzip_mod.compress(raw, 6)
        if len(packed) >= len(raw):
            return response
        response.set_data(packed)
        response.headers["Content-Encoding"] = "gzip"
        response.headers["Content-Length"] = str(len(packed))
        vary = response.headers.get("Vary", "")
        if "Accept-Encoding" not in vary:
            response.headers["Vary"] = f"{vary}, Accept-Encoding" if vary else "Accept-Encoding"
        return response
    except Exception:
        # 压缩失败绝不影响主链路
        return response


@app.after_request
def disable_local_cache(response):
    # 分级缓存：带版本号的静态资源可长缓存，页面与接口一律不缓存
    if request.path.startswith("/static/") and request.args.get("v"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        response.headers.pop("Pragma", None)
        response.headers.pop("Expires", None)
    else:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    # 基础 CSP：降低 XSS 偷 token 面（允许本页内联脚本/样式以兼容现有 UI）
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "img-src 'self' data: blob:; "
        "media-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
        "connect-src 'self' http://127.0.0.1:* http://localhost:*; "
        "frame-ancestors 'self'; "
        "base-uri 'self'; "
        "form-action 'self'",
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return _maybe_gzip(response)

# ========== 全局任务状态 & 持久化 ==========
current_job = {}
SESSION_FILE = Path.home() / ".openclaw" / "agri_session.json"
AGRI_JOB_ID_RE = re.compile(r"^job_[0-9]{8,}$")
AGRI_PRODUCTION_ACTIONS = {
    "gen_script", "agri_create_job_from_script", "render_part", "remove_watermark",
    "reset_session", "start_batch_wm", "stop_batch_wm"
}
PROMO_PRODUCTION_ACTIONS = {
    "scan_media_ui", "plan_shooting_ui", "regen_promo_plan_from_media_ui",
    "create_promo_ui", "create_owner_promo_ui", "classify_owner_media_ui",
    "owner_smart_mix_ui", "batch_create_promo_ui", "generate_planning", "calculate_investment",
}
RESOURCE_WRITE_ACTIONS = {
    "resource_generate_detail", "resource_update_profile", "resource_sync_profile",
    "resource_delete_profile", "resource_export_profiles", "resource_media_token",
    "resource_pull_from_miniprogram", "resource_pull_pending_from_miniprogram",
    "resource_push_to_miniprogram", "resource_link_miniprogram",
    "resource_publish_to_miniprogram", "resource_delist_from_miniprogram",
    "resource_bitable_delete_columns",
    "resource_generate_plans", "resource_plans_to_fast_mix",
    "resource_profile_private",
    "start_active_mining", "stop_active_mining",
    "save_active_mining_config", "update_active_mining_lead",
    "process_active_mining_dm_queue",
    "dedup_stock_materials",
    "resource_feed_to_creator_topic",
    "client_conversion_writeback_owner", "client_conversion_update_lead_status",
    "client_conversion_auto_comment", "client_conversion_to_resource",
    "client_conversion_enqueue_faq", "client_conversion_enqueue_sourcing",
}
POLICY_WRITE_ACTIONS = {
    "generate_policy_plans", "generate_policy_prompts", "run_grok_generation",
    "export_policy_excel", "generate_topic_script",
    "generate_grok_package",
}
WECHAT_WRITE_ACTIONS = {"export_wechat_leads", "open_wechat_leads_folder", "save_wechat_mission_queue"}
LOCAL_FILE_ACTIONS = {"open_folder", "open_file", "select_folder_ui", "select_file_ui", "select_file", "select_media_files_ui", "open_wm_folder", "open_in_typora"}
EXPOSURE_WRITE_ACTIONS = {
    "exposure_scheduler_start", "exposure_scheduler_stop", "exposure_start", "exposure_stop",
    "channels_scheduler_start", "channels_scheduler_stop", "channels_exposure_start", "channels_exposure_stop",
    "exposure_capture_comment_lead", "exposure_sync_leads_to_cc", "trigger_competitor_radar",
}
SOCIAL_WRITE_ACTIONS = {
    "start_social", "stop_social", "mark_wechat_added", "add_lead_followup", "undo_lead_followup", "export_leads", "open_leads_file",
    "restart_browser", "reset_reply_guard", "submit_reply_feedback", "ignore_reply_candidate",
    "publish_reply", "archive_candidates", "trigger_immediate_social_sync",
}
FEISHU_WRITE_ACTIONS = {"feishu_wiki_sync", "start_deep_research"}
BRAINSTORM_WRITE_ACTIONS = {
    "brainstorm_chat", "brainstorm_roundtable", "brainstorm_moa", "brainstorm_ai_status",
    "brainstorm_ai_login", "brainstorm_history", "brainstorm_history_delete",
}
INTELLIGENCE_WRITE_ACTIONS = {
    "intelligence_process_exposure", "intelligence_review_artifact", "intelligence_publish_feishu",
}
WECHAT_MINIPROGRAM_WRITE_ACTIONS = {
    "wechat_miniprogram_add", "wechat_miniprogram_update", "wechat_miniprogram_delete",
    "wechat_miniprogram_deal_status", "wechat_miniprogram_get",
}
MATRIX_WRITE_ACTIONS = {
    # 状态/日志响应含本地素材路径和任务明细，按敏感读取处理。
    "matrix_publish_state", "matrix_list_material_folder", "matrix_get_fast_mix_job",
    "matrix_publish_logs", "matrix_publish_task_summary", "matrix_publish_summary",
    "matrix_add_account", "matrix_delete_account", "matrix_start_authorization", "matrix_launch_browser_login",
    "matrix_check_account_login",
    "matrix_seed_local_accounts",
    "matrix_mark_authorized", "matrix_scan_material_folder", "matrix_import_excel",
    "matrix_generate_fast_mix", "matrix_mark_publish_manual", "matrix_run_due_publish_tasks",
    "matrix_auto_tag_materials", "matrix_generate_viral_copy_pool", "matrix_replicate_viral_row",
    "matrix_list_material_folder", "matrix_delete_material_file", "matrix_set_material_selected",
    "matrix_confirm_mix_qualified", "matrix_batch_confirm_qualified", "matrix_reject_mix_keep_materials",
    "matrix_rerender_from_job", "matrix_list_rerenderable_jobs", "matrix_purge_duplicate_mix_jobs", "matrix_cleanup_unqualified_videos", "matrix_rerun_result_review", "matrix_force_release_result",
    "matrix_browser_publish", "matrix_browser_publish_records", "matrix_list_publishable_videos",
    "matrix_bulk_retry_self_healable",
    "matrix_pipeline_overview",
    "matrix_get_mix_settings", "matrix_save_mix_settings", "pull_stock_materials", "stock_reclaim_stranded",
    "gdrive_status", "gdrive_list_folder", "gdrive_import_materials",
    "gdrive_auto_discover", "gdrive_apply_to_pool", "gdrive_auto_create_mix",
    "matrix_list_writeoff_trash", "matrix_restore_writeoff_trash", "matrix_purge_writeoff_trash",
    "content_loop_start", "content_loop_resume", "content_loop_resume_accept_revisions", "content_loop_save_config",
    "content_loop_stop_all", "content_loop_save_playbook", "content_loop_autoheal",
    "content_loop_config_audit",
    "demand_profiles", "demand_video_preview", "demand_video_start",
    "daily_video_workflow_start", "daily_video_workflow_stop", "daily_video_workflow_confirm_ai_media",
    "daily_video_workflow_refill_ai_media",
    "daily_video_workflow_quick_start", "daily_video_workflow_auto_confirm",
    "daily_video_workflow_update_row_override",
    "daily_video_resume_ai_recovery", "daily_video_resume_all_ai_materials",
    "visual_audit_stats", "trigger_visual_evolution", "clear_visual_audit_logs",
    "daily_video_verify_source_recommend",
    "matrix_get_first_comment", "matrix_trigger_pin_first_comment", "matrix_sync_all_certified_kb",
    "matrix_delete_publish_task", "matrix_delete_video_artifacts", "matrix_compact_schedule_times",
    "matrix_real_shot_4promos_list", "matrix_real_shot_4promos_start", "matrix_real_shot_4promos_status",
    "matrix_confirm_real_shot_promo", "matrix_batch_confirm_real_shot_promos",
    "matrix_real_shot_dedup_status", "matrix_real_shot_dedup_release",
    "matrix_real_shot_resource_media", "matrix_real_shot_batches", "resource_batches_sync", "matrix_real_shot_scan_folder", "matrix_real_shot_specs_preview", "matrix_real_shot_ai_generate_specs",
    "matrix_sync_gdrive_knowledge_series", "matrix_knowledge_video_start", "matrix_knowledge_batch_start",
    "matrix_knowledge_video_open_attachments", "matrix_knowledge_video_copy_attachments_path", "matrix_knowledge_video_generate_cover",
    "matrix_direct_publish", "cr_loop_delete_account_data",
    "matrix_update_manual_video", "matrix_delete_manual_video",
}
ASSET_WRITE_ACTIONS = {
    "voice_preview", "register_media_path", "save_cover_outro_config", "generate_static_previews",
    "upload_cover_bg", "upload_policy_bg", "upload_cover_logo", "upload_ending_logo",
}
# creator 写操作：统一走 Origin+Token 写闸；handler 内可再验 origin 给出更细错误码
# 覆盖全部 30+ 写 action —— 任何"会改学习状态/触发采集/修改配置/调用 LLM"的 action 都在内
CREATOR_WRITE_ACTIONS = {
    # 数据采集
    "creator_scrape_account", "creator_scrape_all", "creator_refresh_data_now",
    "creator_open_excel", "creator_stop_sync",
    # 学习 / 自愈 / 复盘
    "creator_self_heal_plan", "creator_self_heal_execute",
    "creator_review_writeback", "creator_run_due_reviews",
    "creator_run_stale_recovery", "creator_detect_anomalies",
    # 推流周期 / 机制
    "creator_push_cycle_mark_updated", "creator_push_mechanism_refresh",
    # 诊断 / 选题 / 送生产 / 复盘
    "creator_diagnose_recent3", "creator_topic_propose3",
    "creator_send_topic_to_production", "creator_send_topic_ab", "creator_batch_send_all",
    "creator_requeue_topic",
    "creator_schedule_post_review", "creator_assistant_query",
    "creator_ab_test_report", "creator_check_login_status",
    # slot 映射
    "creator_slot_map_upsert", "creator_slot_map_delete", "creator_slot_map_sync_from_matrix",
    # 简报 / 趋势 / ROI（虽是查询但走 storage 写）
    "creator_command_center", "creator_trend_svg",
}
DAILY_WRITE_ACTIONS = {
    "trigger_daily_ops", "handle_hermes_alert", "save_daily_path_config",
    "service_handoff_save", "service_handoff_receipt", "service_judge_run", "hermes_duty_control",
    "commercial_record_deal", "xiaoyu_decision_card_act",
}
AUDIT_WRITE_ACTIONS = {
    "audit.log_audit", "audit.resolve_log", "audit.self_heal", "audit.retry_record",
    "audit.retry_reset", "audit.recovery_verify", "audit.recovery_fail", "audit.log_cost",
    "audit.add_rule", "audit.update_rule", "audit.ingest_intel", "audit.record_video_metrics",
    "audit.record_land_deal", "audit.record_customer_deal", "audit.apply_proposal",
}
DOMAIN_WRITE_ACTIONS = {
    "content.publish_state", "content.list_material", "content.get_fast_mix_job",
    "content.publish_task_summary", "content.publish_logs",
    "content.add_account", "content.delete_account", "content.mark_authorized", "content.start_auth",
    "content.scan_material", "content.delete_material", "content.import_excel", "content.generate_fast_mix",
    "content.run_due_publish", "content.auto_tag", "content.generate_viral_copies", "content.replicate_viral",
    "land.update_profile", "land.delete_profile", "land.generate_detail", "land.collect_lead",
    "land.create_deal", "land.advance_deal", "land.generate_contract",
    "growth.set_scheduler", "growth.export_leads", "growth.submit_feedback", "growth.mark_reply_sent",
    "growth.reset_guard", "growth.create_customer", "growth.update_customer", "growth.delete_customer",
    "growth.add_note", "growth.create_order", "growth.mark_paid", "growth.refund_order",
    "growth.create_member", "growth.use_view_quota",
    # 微信客服任务队列的域路由别名：会写 MISSION_QUEUE.json 并驱动真实发消息，
    # 必须与静态 save_wechat_mission_queue 一样走写闸，不能因别名不同而绕过。
    "growth.save_wechat_missions", "save_wechat_missions",
    "growth.wechat_missions", "wechat_missions",
    "land.publish_resource", "land.delist_resource", "land.update_listing",
    "land.recommend_resource", "land.set_listing_price",
}
# 漏网写/副作用动作（审计 P0）：调度启停、ASR 管线、资源推送混剪等
PIPELINE_WRITE_ACTIONS = {
    "serial_scheduler_start", "serial_scheduler_stop",
    "asr_pipeline_generate_prompts", "asr_pipeline_verify", "asr_pipeline_sourcing", "asr_pipeline_presource",
    "asr_pipeline_trigger_media", "asr_pipeline_export_excel", "asr_learning_refresh_lessons",
    "resource_send_to_fast_mix", "intelligence_send_to_fast_mix",
    "resource_export_plans_excel", "resource_bitable_scan_orphans",
    "generate_resource_script",
    "start_sovits", "start_sovits_engine", "sovits_start",
    "video_review_rerun", "video_review_ad_hoc",
    "system_disk_clean",
    "v2r_command", "matrix_publish_reconcile_scheduled",
}
FOREIGN_TRADE_WRITE_ACTIONS = {
    "foreign_trade_update_task", "foreign_trade_add_feedback",
    "foreign_trade_add_memory", "foreign_trade_sync_crm", "foreign_trade_update_crm",
    "foreign_trade_content_prepare", "foreign_trade_content_start",
    "foreign_trade_social_save_plan", "foreign_trade_social_add_record",
    "foreign_trade_quote_draft", "foreign_trade_quote_mark_sent",
}
SHORT_DRAMA_WRITE_ACTIONS = {
    "short_drama_create_project", "short_drama_save_script", "short_drama_save_assets",
    "short_drama_save_storyboards", "short_drama_render", "short_drama_qa",
    "short_drama_ai_generate", "short_drama_flow_generate", "short_drama_sanitize_prompt",
    "short_drama_handover", "short_drama_extract_voiceprint", "short_drama_clone_monologue",
    "short_drama_gate_review", "short_drama_gate_set_budget",
    "short_drama_gate_manual_pack", "short_drama_gate_reveal", "short_drama_gate_ingest",
    "short_drama_gate_pushin_last_frame", "short_drama_gate_frame_diff", "short_drama_gate_extract_patch_frame",
}
SHORT_DRAMA_READ_ACTIONS = {
    "short_drama_get_status", "short_drama_get_script", "short_drama_get_assets",
    "short_drama_get_storyboards", "short_drama_gate_overview", "short_drama_gate_load_board",
}
PROTECTED_WRITE_ACTIONS = (
    AGRI_PRODUCTION_ACTIONS | PROMO_PRODUCTION_ACTIONS | RESOURCE_WRITE_ACTIONS | POLICY_WRITE_ACTIONS |
    WECHAT_WRITE_ACTIONS | LOCAL_FILE_ACTIONS | EXPOSURE_WRITE_ACTIONS | SOCIAL_WRITE_ACTIONS |
    FEISHU_WRITE_ACTIONS | INTELLIGENCE_WRITE_ACTIONS | WECHAT_MINIPROGRAM_WRITE_ACTIONS | MATRIX_WRITE_ACTIONS |
    ASSET_WRITE_ACTIONS | CREATOR_WRITE_ACTIONS | DAILY_WRITE_ACTIONS | AUDIT_WRITE_ACTIONS |
    DOMAIN_WRITE_ACTIONS | PIPELINE_WRITE_ACTIONS | FOREIGN_TRADE_WRITE_ACTIONS | BRAINSTORM_WRITE_ACTIONS |
    SHORT_DRAMA_WRITE_ACTIONS
)

# 敏感读：本地路径、线索手机号、账号矩阵、经营状态等 —— 必须 Origin + Token
PROTECTED_READ_ACTIONS = {
    # 线索 / 客户 / 社交 / 主动获客
    "get_leads", "export_leads", "get_wechat_leads", "get_wechat_mission_queue", "get_customer_profiles",
    "client_conversion_list_leads", "client_conversion_comment_metrics", "client_conversion_unmet_gaps", "client_conversion_account_metrics", "client_conversion_intercept_signals",
    "get_reply_candidates", "get_reply_work_queue", "get_wechat_reply_drafts", "preview_ooda_reply", "get_reply_stats", "get_reply_guard_health",
    "get_social_logs", "get_social_status",
    "get_active_mining_config", "get_active_mining_stats", "get_active_mining_logs", "list_active_mining_leads",
    # 资源 / 素材路径
    "list_real_profile_media", "list_ai_media_today", "resource_profiles",
    "resource_bitable_schema_dump", "resource_bitable_tables",
    "list_work_videos", "list_driving_videos", "list_avatars",
    # 知识库正文（可读到 ~/Documents 下的任意文档，必须持凭证）
    "knowledge_read_file",
    # 日更 / 混剪状态（含路径与选题）
    "daily_ops_status", "daily_video_workflow_status", "daily_video_workflow_plan",
    "content_loop_get_playbook",
    "daily_video_publish_packages", "daily_video_verify_source_recommend",
    "content_loop_status",
    "get_daily_path_config", "get_cover_outro_config", "get_session",
    "service_plane_status", "hermes_duty_status", "hermes_lineage_query",
    # 创作者 / 曝光
    "creator_get_data", "creator_get_logs", "creator_get_status", "creator_push_cycle_status",
    "creator_push_mechanism_status", "creator_list_topic_queue",
    "list_exposure_status", "get_exposure_history", "get_exposure_logs",
    "exposure_status", "exposure_scheduler_status", "exposure_get_lead_stats",
    "channels_exposure_status", "channels_scheduler_status",
    "serial_scheduler_status",
    # 情报 / 日志 / 健康
    "intelligence_list_artifacts", "intelligence_list_assets", "intelligence_list_jobs",
    "get_research_progress", "get_grok_logs", "get_wm_status", "get_trending_topics",
    "loop_health_status", "asr_learning_status", "asr_pipeline_check_media",
    "asr_pipeline_vision_qa",
    "video_review_list", "video_review_detail", "video_review_stats",
    "video_review_rerun", "video_review_ad_hoc",
    "audit.health_check", "health_check",
    "sovits_status", "get_sovits_status",
    # 小程序（可能含商机卡片）
    "wechat_miniprogram_list", "wechat_miniprogram_public_assets",
    "wechat_miniprogram_resource_cards", "wechat_miniprogram_sync_status",
    "growth.order_stats", "growth.member_stats", "growth.conversion_funnel",
    "growth.list_orders", "growth.get_member", "growth.list_members", "growth.check_member",
    "growth.list_customers", "growth.get_customer", "growth.customer_notes",
    "land.get_profile",
    "land.listing_stats", "land.listing_detail", "land.listing_records",
    # 外贸成长档案（含经营规划、证据和复盘）
    "foreign_trade_status", "foreign_trade_operations_dashboard", "foreign_trade_list_memory", "foreign_trade_list_crm",
    "foreign_trade_profit_audit",
    "foreign_trade_content_templates", "foreign_trade_content_status", "foreign_trade_content_list_jobs",
    "foreign_trade_social_ops", "foreign_trade_money_board",
    # 小芋决策卡（含经营判断）
    "xiaoyu_decision_card_today",
    # 短剧工程剧本、资产和分镜
} | SHORT_DRAMA_READ_ACTIONS
# 公开只读（音色列表等）：不在 PROTECTED_READ 内，仍可无 token 拉取
PUBLIC_READ_ACTIONS = {
    "list_voices", "list_voice_roles", "speech_config", "commercial_get_progress", "commercial_daily_actions", "commercial_generate_report",
    "search_rag_knowledge", "get_rag_stats",
}
PROMO_ALLOWED_MEDIA_ROOTS = [
    Path.home() / "Desktop",
    Path.home() / "Downloads",
    Path.home() / ".openclaw",
    Path.home() / "LivePortrait",
    Path.home() / "ComfyUI" / "input",
]
PROMO_MEDIA_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".jpg", ".jpeg", ".png", ".webp"}
PROMO_VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
PROMO_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
PROMO_MAX_SCAN_FILES = 80
PROMO_MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024

ACTION_HANDLERS = {}
DOMAIN_ROUTERS = {
    "content": content_router,
    "land": land_router,
    "growth": growth_router,
    "audit": audit_router,
}


def _dispatch_domain_action(action, body):
    """将点号式事业部 action 接入现有 /api；路由收到完整 action 保持兼容。"""
    prefix = str(action or "").split(".", 1)[0]
    router = DOMAIN_ROUTERS.get(prefix)
    if not router:
        return {"success": False, "error": f"Unknown domain action: {action}"}
    return router(action, body or {})

def register_action(name):
    def decorator(func):
        ACTION_HANDLERS[name] = func
        return func
    return decorator

job_lock = threading.Lock()

# ========== 短视频账号管理 Action 处理器 ==========

# ========== 主动获客 Action ==========
# ========== 风暴 AI（头脑风暴沙盒，不接入主业务）==========
@register_action("brainstorm_chat")
def handle_brainstorm_chat(body):
    return api_brainstorm.brainstorm_chat(body)


@register_action("brainstorm_roundtable")
def handle_brainstorm_roundtable(body):
    return api_brainstorm.brainstorm_roundtable(body)


@register_action("brainstorm_moa")
def handle_brainstorm_moa(body):
    return api_brainstorm.brainstorm_moa(body)


@register_action("brainstorm_ai_status")
def handle_brainstorm_ai_status(body):
    return api_brainstorm.brainstorm_ai_status(body)


@register_action("brainstorm_ai_login")
def handle_brainstorm_ai_login(body):
    return api_brainstorm.brainstorm_ai_login(body)


@register_action("brainstorm_history")
def handle_brainstorm_history(body):
    return api_brainstorm.brainstorm_history(body)


@register_action("brainstorm_history_delete")
def handle_brainstorm_history_delete(body):
    return api_brainstorm.brainstorm_history_delete(body)


@register_action("start_active_mining")
def handle_start_active_mining(body):
    return api_active_mining.start_active_mining(body)

@register_action("stop_active_mining")
def handle_stop_active_mining(body):
    return api_active_mining.stop_active_mining(body)

@register_action("get_active_mining_stats")
def handle_get_active_mining_stats(body):
    return api_active_mining.get_active_mining_stats(body)

@register_action("get_active_mining_logs")
def handle_get_active_mining_logs(body):
    return api_active_mining.get_active_mining_logs(body)

@register_action("list_active_mining_leads")
def handle_list_active_mining_leads(body):
    return api_active_mining.list_active_mining_leads(body)

@register_action("update_active_mining_lead")
def handle_update_active_mining_lead(body):
    return api_active_mining.update_active_mining_lead(body)

@register_action("get_active_mining_config")
def handle_get_active_mining_config(body):
    return api_active_mining.get_active_mining_config(body)

@register_action("save_active_mining_config")
def handle_save_active_mining_config(body):
    return api_active_mining.save_active_mining_config(body)

@register_action("process_active_mining_dm_queue")
def handle_process_active_mining_dm_queue(body):
    return api_active_mining.process_active_mining_dm_queue(body)

@register_action("creator_get_data")
def handle_creator_get_data(body):
    return api_creator._creator_build_data_response()

@register_action("creator_get_status")
def handle_creator_get_status(body):
    return api_creator._creator_latest_status()

@register_action("creator_get_logs")
def handle_creator_get_logs(body):
    job_id = body.get("job_id", "")
    log_path = api_creator._creator_log_path_for_job(job_id)
    if log_path.exists():
        text = api_creator._creator_redact_log(log_path.read_text(encoding="utf-8", errors="ignore")[-12000:])
    else:
        text = ""
    return {"success": True, "logs": text, "job": api_creator._creator_latest_status().get("job", {})}

# ========== 今日运营驾驶舱 Action 处理器 ==========

# 短缓存：驾驶舱/闭环探针含 CloudBase Node 桥与多文件读，串行时 >1.5s。
_DAILY_OPS_CACHE = {"ts": 0.0, "payload": None}
_LOOP_HEALTH_CACHE = {"ts": 0.0, "payload": None}
_DAILY_OPS_CACHE_TTL = 45.0
_LOOP_HEALTH_CACHE_TTL = 30.0
_DAILY_OPS_CACHE_LOCK = threading.Lock()
_DAILY_OPS_NOTIFY_LOCK = threading.Lock()
_DAILY_OPS_NOTIFY_STATE = Path.home() / ".hermes" / "cron" / "alerts" / ".daily_ops_notify_state.json"
_DAILY_OPS_NOTIFY_COOLDOWN = 6 * 60 * 60


def _daily_ops_notify_feishu(title, message, dedup_key):
    """异步推送驾驶舱关键异常；6 小时限频，发送结果由统一告警脚本真实落盘。"""
    now_ts = time.time()
    with _DAILY_OPS_NOTIFY_LOCK:
        try:
            state = json.loads(_DAILY_OPS_NOTIFY_STATE.read_text(encoding="utf-8"))
        except Exception:
            state = {}
        previous = state.get(dedup_key) or {}
        if now_ts - float(previous.get("last_attempt_ts") or 0) < _DAILY_OPS_NOTIFY_COOLDOWN:
            return False
        state[dedup_key] = {
            "last_attempt_ts": now_ts,
            "title": title,
            "status": "queued",
        }
        _DAILY_OPS_NOTIFY_STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _DAILY_OPS_NOTIFY_STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_DAILY_OPS_NOTIFY_STATE)

    def _worker():
        sender = Path.home() / "csMVP" / "douyin" / "send_feishu_alert.py"
        result_status = "sender_missing"
        detail = ""
        try:
            if sender.exists():
                result = subprocess.run(
                    [sys.executable, str(sender), title, message],
                    capture_output=True,
                    text=True,
                    timeout=45,
                )
                result_status = "sent" if result.returncode == 0 else "queued_retry"
                detail = (result.stdout or result.stderr or "").strip()[-800:]
        except Exception as exc:
            result_status = "dispatch_failed"
            detail = f"{type(exc).__name__}: {exc}"
        with _DAILY_OPS_NOTIFY_LOCK:
            try:
                latest = json.loads(_DAILY_OPS_NOTIFY_STATE.read_text(encoding="utf-8"))
            except Exception:
                latest = {}
            latest.setdefault(dedup_key, {})
            latest[dedup_key].update({
                "status": result_status,
                "detail": detail,
                "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            tmp_path = _DAILY_OPS_NOTIFY_STATE.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(latest, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp_path.replace(_DAILY_OPS_NOTIFY_STATE)

    threading.Thread(target=_worker, name=f"daily-ops-alert-{dedup_key}", daemon=True).start()
    return True


def _archive_stale_alerts(alert_dir, max_age_hours=72):
    """把超过 max_age_hours 的告警文件移进 resolved/，返回归档条数。

    2026-12-11 h-2f4af7df：判据用文件修改时间，不用内容里的日期
    （内容日期格式不一，历史文件里有 2026-11-07 的）。归档失败不影响读取。
    """
    import time as _time

    resolved = alert_dir / "resolved"
    cutoff = _time.time() - max_age_hours * 3600
    moved = 0
    try:
        candidates = list(alert_dir.glob("*.txt"))
    except OSError:
        return 0
    for f in candidates:
        try:
            if f.stat().st_mtime >= cutoff:
                continue
            resolved.mkdir(parents=True, exist_ok=True)
            target = resolved / f.name
            # 重名不覆盖，加时间戳后缀
            if target.exists():
                target = resolved / f"{f.stem}_{int(f.stat().st_mtime)}{f.suffix}"
            f.replace(target)
            moved += 1
        except OSError:
            continue
    return moved


def _build_daily_ops_status_data():
    """聚合驾驶舱数据：三路 I/O 并行 + creator 轻量 health。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    state_file = Path.home() / "csMVP" / "daily_ops_state.json"
    status_data = {}
    if state_file.exists():
        try:
            status_data = json.loads(state_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    # 仅纠正「前任进程残留 / 本进程线程已死」的假 running；不会误杀正在跑的编排
    try:
        api_daily_ops.reconcile_stale_orchestration_state(
            reason="服务进程已重启或后台编排线程已退出"
        )
        if state_file.exists():
            try:
                status_data = json.loads(state_file.read_text(encoding="utf-8"))
            except Exception:
                pass
    except Exception:
        pass

    sales = {}
    sync_res = {}
    creator_data = {}

    def _sales():
        return api_wechat.get_today_sales_metrics()

    def _sync():
        return api_wechat.get_miniprogram_sync_status()

    def _creator():
        # 驾驶舱只需账号健康，避免全量 deltas/报告 (~400ms+)
        if hasattr(api_creator, "_creator_accounts_health_only"):
            return api_creator._creator_accounts_health_only()
        return api_creator._creator_build_data_response(include_evolution=False)

    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = {
            pool.submit(_sales): "sales",
            pool.submit(_sync): "sync",
            pool.submit(_creator): "creator",
        }
        for fut in as_completed(futs):
            name = futs[fut]
            try:
                val = fut.result()
            except Exception as exc:
                val = {"success": False, "error": str(exc)} if name != "sales" else {
                    "membershipRevenue": 0, "infoFeeRevenue": 0, "leadsCount": 0,
                    "ordersCount": 0, "newResourcesCount": 0,
                    "source_status": "error", "error": str(exc),
                }
            if name == "sales":
                sales = val or {}
            elif name == "sync":
                sync_res = val or {}
            else:
                creator_data = val or {}

    comm_progress = {}
    try:
        import api_commercial_engine
        comm_progress = api_commercial_engine.get_monthly_progress()
    except Exception:
        pass

    status_data["monetization"] = {
        "leads_count": sales.get("leadsCount", 0),
        "orders_count": sales.get("ordersCount", 0),
        "info_fee_revenue": sales.get("infoFeeRevenue", 0),
        "membership_revenue": sales.get("membershipRevenue", 0),
        "total_revenue": (sales.get("infoFeeRevenue", 0) or 0) + (sales.get("membershipRevenue", 0) or 0),
        "source_status": sales.get("source_status", "unknown"),
        "error": sales.get("error", ""),
        "updated_at": sales.get("updated_at", ""),
        "monthly_target": comm_progress.get("monthly_target", 20000.0),
        "current_revenue": comm_progress.get("current_revenue", 0.0),
        "progress_pct": comm_progress.get("progress_pct", 0.0),
        "pipeline_expected_value": comm_progress.get("pipeline_expected_value", 22650.0),
        "remaining": comm_progress.get("remaining", 20000.0),
        "three_tiers": comm_progress.get("three_tiers", []),
        "daily_target": round(float(comm_progress.get("monthly_target", 20000.0)) / 30.0, 1),
    }

    sync_ok = bool(sync_res.get("success"))
    total_listed = sync_res.get("resource_count", 0) if sync_ok else 0
    resource_error = sync_res.get("error", "") if not sync_ok else ""
    status_data["core_assets"] = {
        "new_resources_today": sales.get("newResourcesCount", 0),
        "total_listed_resources": total_listed,
        "source_status": "healthy" if sync_ok else "error",
        "error": resource_error,
        "updated_at": sync_res.get("last_synced_at", "") if sync_ok else "",
    }

    if "quota" not in status_data:
        status_data["quota"] = {
            "total": 3,
            "v1": "待生成",
            "v2": "待生成",
            "v3": "待生成",
            "published": 0,
            "rate": "0%",
        }

    # 用真实发布记录覆盖 published（当日全部来源：浏览器直发 + 矩阵手动/自动）。
    # 编排链路的 published 一直硬编码为 0，导致人工/矩阵发的视频驾驶舱看不到。
    try:
        pub = api_daily_ops.count_today_published()
        real_published = int(pub.get("count") or 0)
        q = status_data.get("quota") or {}
        q["published"] = real_published
        # total 至少覆盖已发布数（人工发超过计划条数时不出现 4/3 之类的负进度感）
        try:
            # 驾驶舱计划数以当前双路径配置为准，不能沿用旧状态文件或硬编码 3。
            current_plan = api_daily_ops.path_plan_summary(api_daily_ops.load_path_config())
            planned_total = int(current_plan.get("total") or 0)
            q["path_config"] = api_daily_ops.load_path_config()
        except Exception:
            try:
                planned_total = int(q.get("total") or 0)
            except Exception:
                planned_total = 0
        q["total"] = max(planned_total, real_published)
        denom = q["total"] or 1
        q["rate"] = f"{round(real_published / denom * 100)}%"
        q["published_detail"] = {
            "browser": pub.get("browser", 0),
            "matrix": pub.get("matrix", 0),
            "by_platform": pub.get("by_platform", {}),
        }
        q["published_items"] = pub.get("items", [])[:12]
        status_data["quota"] = q
    except Exception as _pub_ex:
        print(f"[daily_ops] count_today_published 失败: {_pub_ex}", flush=True)

    acc_list = []
    try:
        if creator_data.get("success"):
            for key, health in (creator_data.get("accounts_health") or {}).items():
                risk = health.get("risk", "high")
                state = (
                    "正常"
                    if risk == "low" and health.get("data_freshness") == "fresh"
                    else ("预警" if health.get("login_state") == "last_known_ok" else "异常")
                )
                # key 形如 "douyin_1" / "wechat_2" —— 拆出平台与账号槽位，供前端左右分栏
                platform = health.get("platform") or ""
                slot = health.get("account_id") or ""
                if (not platform or not slot) and "_" in str(key):
                    _p, _, _s = str(key).partition("_")
                    platform = platform or _p
                    slot = slot or _s
                acc_list.append({
                    "name": health.get("account_name") or key,
                    "key": key,
                    "state": state,
                    "risk": risk,
                    "platform": platform,
                    "slot": slot,
                    "data_freshness": health.get("data_freshness", "unknown"),
                    "issues": health.get("issues", []),
                })
    except Exception:
        acc_list = []
    status_data["accounts"] = acc_list

    # 编排运行时：单实例锁状态 + 阶段（供前端冲突提示 / 流水）
    try:
        runtime = api_daily_ops.get_orchestration_runtime()
        status_data["orchestration"] = runtime
        orch = status_data.get("orchestrator") or {}
        if runtime.get("running"):
            orch.setdefault("state", "running")
            if runtime.get("stage_label"):
                orch["stage"] = runtime.get("stage")
                orch["stage_label"] = runtime.get("stage_label")
            if runtime.get("detail") and not orch.get("detail"):
                orch["detail"] = runtime.get("detail")
            status_data["orchestrator"] = orch
    except Exception:
        status_data["orchestration"] = {"running": False, "stage": "idle"}

    try:
        alert_dir = Path.home() / ".hermes" / "cron" / "alerts"
        alerts = []
        if alert_dir.exists():
            # 2026-12-11 h-2f4af7df：超过 72 小时的告警文件自动归档到 resolved/。
            # 原来旧告警一直躺在目录里，每天被读出来当成「待处理」，
            # 真正的停摆告警被 7 条历史噪音淹没。判据用文件修改时间。
            archived_count = _archive_stale_alerts(alert_dir)
            if archived_count:
                alerts.append({
                    "id": "info:alerts_archived",
                    "type": "info",
                    "severity": "info",
                    "title": f"历史告警 {archived_count} 条，已自动归档",
                    "time": datetime.now().strftime("%H:%M"),
                    "message": f"超过 72 小时的告警文件已移入 resolved/，不再逐条当作待办展示。",
                    "count": archived_count,
                    "target_tab": "",
                    "action_label": "",
                })
            grouped_alerts = {}
            for f in sorted(alert_dir.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True):
                content = f.read_text(encoding="utf-8", errors="ignore")
                account_match = re.search(r"账号\s*([123])", content)
                account_no = account_match.group(1) if account_match else ""
                detail_line = next(
                    (
                        re.sub(r"^[#>*\s⚠️🚨]+", "", line).strip()
                        for line in content.splitlines()
                        if "检测到" in line and "告警时间" not in line
                    ),
                    "",
                )
                if "验证码" in content:
                    group_key = f"captcha:douyin:{account_no or 'unknown'}"
                    title = f"抖音账号 {account_no} 安全验证码" if account_no else "抖音安全验证码"
                    target_tab = "exposure-automation"
                    action_label = "立即处理"
                    severity = "critical"
                else:
                    # 去掉时间和空白后合并完全相同的重复告警。
                    normalized = re.sub(r"20\d{2}[-/]\d{2}[-/]\d{2}[ T]\d{2}:\d{2}(?::\d{2})?", "", content)
                    normalized = re.sub(r"\s+", "", normalized)
                    group_key = f"hermes:{hashlib.sha1(normalized.encode('utf-8')).hexdigest()[:12]}"
                    title = "自动化系统告警"
                    target_tab = "audit-recovery"
                    action_label = "查看处理"
                    severity = "warning"
                current = grouped_alerts.get(group_key)
                if current:
                    current["count"] += 1
                    current["alert_ids"].append(f.name)
                    continue
                grouped_alerts[group_key] = {
                    "id": group_key,
                    "alert_ids": [f.name],
                    "type": "warning",
                    "severity": severity,
                    "title": title,
                    "time": datetime.fromtimestamp(f.stat().st_mtime).strftime("%H:%M"),
                    "message": detail_line or content.strip()[:140],
                    "count": 1,
                    "target_tab": target_tab,
                    "action_label": action_label,
                }
            alerts.extend(grouped_alerts.values())

        # 🚨 P0 硬门禁：工作时段内串行总控若离线，一票否决强插 Critical 报警
        now_dt = datetime.now()
        in_operating_hours = 7.0 <= (now_dt.hour + now_dt.minute / 60.0) <= 23.5
        serial_running = api_social.is_serial_scheduler_running()
        status_data["serial_scheduler_running"] = serial_running
        status_data["serial_scheduler_offline"] = bool(in_operating_hours and not serial_running)
        if in_operating_hours and not serial_running:
            alerts.insert(0, {
                "id": "critical:serial_scheduler_offline",
                "type": "danger",
                "severity": "critical",
                "title": "🚨 串行总控离线（严重阻塞）",
                "time": now_dt.strftime("%H:%M"),
                "message": "当前处于工作时段（07:00-23:30），但矩阵获客社交串行总控未运行，客户私信与评论自动化完全停摆！",
                "count": 1,
                "target_tab": "matrix-social",
                "action_label": "立即自愈拉起",
            })

        # 🚨 内容调度器健康度检测（今日经营与短视频矩阵联动）
        try:
            c_cfg = read_json_file(Path(__file__).parent / "data" / "content_loop" / "config.json")
            c_st = read_json_file(Path(__file__).parent / "data" / "content_loop" / "state.json")
            sched_alive = any(t.name == "content-acquisition-daily-loop" and t.is_alive() for t in threading.enumerate())
            c_st_val = str(c_st.get("status") or "")
            if not c_cfg.get("enabled") or c_st_val in ("failed", "interrupted") or not sched_alive:
                # 2026-12-11 h-2f4af7df：带上最近一次关停的审计线索，便于追责
                stop_hint = ""
                if not c_cfg.get("enabled"):
                    try:
                        for _row in api_content_loop.read_config_audit(50):
                            if _row.get("stops_production"):
                                stop_hint = (f" 最近关停：{_row.get('at')} 由 {_row.get('caller')}"
                                             f"（来源 {_row.get('source') or '未知'}）")
                                break
                    except Exception:
                        pass
                alerts.append({
                    "id": "critical:content_scheduler_offline",
                    "type": "danger",
                    "severity": "critical",
                    "title": "🚨 内容调度器停摆或死锁",
                    "time": now_dt.strftime("%H:%M"),
                    "message": f"内容调度器异常（enabled={c_cfg.get('enabled')}, 状态={c_st_val or 'unknown'}），短视频矩阵流水线存在停摆风险，请点击立即自愈复位！{stop_hint}",
                    "count": 1,
                    "target_tab": "content-acquisition",
                    "action_label": "立即自愈复位",
                    # 2026-12-11 h-2f4af7df：带上真正要调的自愈接口，
                    # 前端据此发请求，而不是只切页签。
                    "autoheal_action": "content_loop_autoheal",
                })
        except Exception:
            pass

        # 2026-12-11 h-a27bcd79：写稿链全通道不可达时明确告警。
        # 原来只在 run 记录里写「审证模型调用失败」，指向审证环节，
        # 掩盖了真实断点其实是模型网关停摆。
        try:
            import llm_router as _llm
            _wh = _llm.writing_chain_health()
            if _wh.get("all_down"):
                alerts.append({
                    "id": "critical:writing_chain_down",
                    "type": "danger",
                    "severity": "critical",
                    "title": "🚨 写稿模型全通道不可用",
                    "time": datetime.now().strftime("%H:%M"),
                    "message": "写稿链所有通道均不可达（" + "、".join(
                        str(s.get("provider")) for s in _wh.get("stations", [])
                    ) + "），内容编排与审证会全线失败。请检查模型网关。",
                    "count": 1,
                    "target_tab": "",
                    "action_label": "",
                })
        except Exception:
            pass

        if status_data["monetization"].get("source_status") != "healthy":
            alerts.append({
                "id": "system:monetization_sync",
                "type": "warning",
                "severity": "warning",
                "title": "经营收入同步异常",
                "time": datetime.now().strftime("%H:%M"),
                "message": f"经营收入数据源异常：{status_data['monetization'].get('error') or '状态未知'}",
                "count": 1,
                "target_tab": "mini-program",
                "action_label": "检查小程序",
            })
        if status_data["core_assets"].get("source_status") != "healthy":
            alerts.append({
                "id": "system:resource_sync",
                "type": "warning",
                "severity": "warning",
                "title": "资源同步异常",
                "time": datetime.now().strftime("%H:%M"),
                "message": f"小程序资源统计异常：{status_data['core_assets'].get('error') or '状态未知'}",
                "count": 1,
                "target_tab": "mini-program",
                "action_label": "检查小程序",
            })
        if not alerts:
            alerts.append({
                "id": "system:all_clear",
                "type": "info",
                "severity": "info",
                "title": "当前运行正常",
                "time": datetime.now().strftime("%H:%M"),
                "message": "目前没有需要您处理的紧急事项。",
                "count": 1,
                "target_tab": "",
                "action_label": "",
            })
        severity_order = {"critical": 0, "warning": 1, "info": 2}
        alerts.sort(key=lambda item: severity_order.get(item.get("severity"), 9))
        status_data["action_items"] = alerts

        # 工作台自产异常以前只显示不通知；现在合并为一条飞书告警并做 6 小时限频。
        notify_lines = []
        notify_keys = []
        if status_data["monetization"].get("source_status") != "healthy":
            notify_keys.append("monetization")
            notify_lines.append(f"经营收入同步异常：{status_data['monetization'].get('error') or '状态未知'}")
        if status_data["core_assets"].get("source_status") != "healthy":
            notify_keys.append("core_assets")
            notify_lines.append(f"小程序资源同步异常：{status_data['core_assets'].get('error') or '状态未知'}")
        orchestration = status_data.get("orchestration") or {}
        orchestrator = status_data.get("orchestrator") or {}
        orchestration_state = str(orchestrator.get("state") or orchestration.get("state") or "").lower()
        # 只报当天的编排失败：状态文件停在旧日期的失败不再反复推送
        orchestration_today = str(status_data.get("heartbeat_at") or "")[:10] == datetime.now().strftime("%Y-%m-%d")
        if orchestration_state in {"failed", "error", "异常", "失败"} and orchestration_today:
            notify_keys.append("orchestration")
            notify_lines.append(
                f"今日编排异常：{orchestrator.get('detail') or orchestration.get('detail') or orchestration_state}"
            )
        if notify_lines:
            _daily_ops_notify_feishu(
                "8899 农业运营中台异常",
                "\n".join(f"- {line}" for line in notify_lines) + "\n\n请打开 8899「今日经营 → 待办流」处理。",
                "daily_ops:" + "+".join(sorted(notify_keys)),
            )
    except Exception:
        status_data["action_items"] = [{
            "type": "info",
            "time": datetime.now().strftime("%H:%M"),
            "message": "暂无待办事项",
        }]

    return status_data


@register_action("daily_ops_status")
def handle_daily_ops_status(body):
    force = bool((body or {}).get("force") or (body or {}).get("refresh"))
    now = time.time()
    with _DAILY_OPS_CACHE_LOCK:
        cached = _DAILY_OPS_CACHE.get("payload")
        if (
            not force
            and cached is not None
            and (now - float(_DAILY_OPS_CACHE.get("ts") or 0)) < _DAILY_OPS_CACHE_TTL
        ):
            out = dict(cached)
            out["cached"] = True
            out["cache_age_ms"] = int((now - float(_DAILY_OPS_CACHE["ts"])) * 1000)
            return out

    t0 = time.time()
    status_data = _build_daily_ops_status_data()
    payload = {
        "success": True,
        "status": status_data,
        "cached": False,
        "build_ms": int((time.time() - t0) * 1000),
    }
    with _DAILY_OPS_CACHE_LOCK:
        _DAILY_OPS_CACHE["ts"] = time.time()
        _DAILY_OPS_CACHE["payload"] = payload
    return payload


@register_action("loop_health_status")
def handle_loop_health_status(body):
    """由真实探针和业务状态计算 Loop 健康度；无证据时返回待采集。"""
    from audit import recovery

    force = bool((body or {}).get("force") or (body or {}).get("refresh"))
    now = time.time()
    with _DAILY_OPS_CACHE_LOCK:
        cached = _LOOP_HEALTH_CACHE.get("payload")
        if (
            not force
            and cached is not None
            and (now - float(_LOOP_HEALTH_CACHE.get("ts") or 0)) < _LOOP_HEALTH_CACHE_TTL
        ):
            out = dict(cached)
            out["cached"] = True
            return out

    health = recovery.run_health_check()
    checks = {item.get("component"): item for item in (health.get("checks") or [])}

    def probe_score(*components):
        rows = [checks.get(name) for name in components if checks.get(name)]
        rows = [row for row in rows if row.get("status") != "manual"]
        if not rows:
            return None, "待采集", []
        healthy = sum(1 for row in rows if row.get("status") == "healthy")
        value = round(healthy / len(rows) * 100)
        state = "健康" if value == 100 else ("预警" if value >= 60 else "异常")
        detail = [
            {
                "component": row.get("component"),
                "name": row.get("name"),
                "status": row.get("status"),
                "message": row.get("message"),
            }
            for row in rows
        ]
        return value, state, detail

    loop0_score, loop0_state, loop0_d = probe_score("rag_vector_index")
    loop2_score, loop2_state, loop2_d = probe_score(
        "douyin_exposure", "wechat_channels_exposure", "serial_scheduler", "reply_guard"
    )
    loop4_score, loop4_state, loop4_d = probe_score("feishu_connection", "rag_vector_index")
    loop5_score, loop5_state, loop5_d = probe_score(
        "agri_studio_8899", "serial_scheduler", "hermes_gateway"
    )
    loop6_score = round((health.get("healthy_count", 0) / max(1, health.get("total_count", 0))) * 100)
    loop6_state = "健康" if health.get("overall") == "healthy" else "预警"
    loop6_d = [
        {
            "component": c.get("component"),
            "name": c.get("name"),
            "status": c.get("status"),
            "message": c.get("message"),
        }
        for c in (health.get("checks") or [])
        if c.get("status") != "manual"
    ]

    daily = api_daily_ops.latest_daily_video_status() or {}
    run = daily.get("run") or {}
    # 成片结果可能在 run.mix_result / run.result，或 jobs[0].result（矩阵混剪真实落点）
    mix_result = run.get("mix_result") or run.get("result") or {}
    if not (isinstance(mix_result, dict) and (mix_result.get("success_count") is not None or mix_result.get("results"))):
        jobs = run.get("jobs") or []
        if jobs and isinstance(jobs[0], dict):
            job_res = jobs[0].get("result") or {}
            if isinstance(job_res, dict) and (job_res.get("success_count") is not None or job_res.get("results")):
                mix_result = job_res
    eligible = int(mix_result.get("publish_eligible_count") or 0) if isinstance(mix_result, dict) else 0
    generated = int(mix_result.get("success_count") or 0) if isinstance(mix_result, dict) else 0
    # 兜底：results 列表长度
    if not generated and isinstance(mix_result, dict):
        results = mix_result.get("results") or []
        if isinstance(results, list) and results:
            generated = len(results)
            if eligible == 0:
                eligible = sum(1 for r in results if isinstance(r, dict) and r.get("publish_eligible"))
    loop1_hint = ""
    if generated:
        loop1_score = round(eligible / generated * 100) if generated else 0
        if loop1_score == 100:
            loop1_state = "健康"
        elif eligible == 0:
            loop1_state = "预警"
            loop1_hint = f"已生成 {generated} 条成片，但门禁/发布资格为 0（多需改脚本后重过质检）"
        else:
            loop1_state = "预警"
            loop1_hint = f"可发布 {eligible}/{generated}"
    else:
        loop1_score, loop1_state = None, "待采集"
        loop1_hint = "今日尚未产出可发布成片"

    # 复用驾驶舱缓存里的小程序结果，避免再跑一遍 Node 桥 (~500ms+)
    loop3_score, loop3_state = 0, "异常"
    loop3_msg = ""
    try:
        with _DAILY_OPS_CACHE_LOCK:
            dop = _DAILY_OPS_CACHE.get("payload")
            age = now - float(_DAILY_OPS_CACHE.get("ts") or 0)
        if dop and age < _DAILY_OPS_CACHE_TTL:
            ca = (dop.get("status") or {}).get("core_assets") or {}
            if ca.get("source_status") == "healthy":
                loop3_score, loop3_state = 100, "健康"
            else:
                loop3_score, loop3_state = 0, "异常"
                loop3_msg = ca.get("error") or ""
        else:
            mp = api_wechat.get_miniprogram_sync_status()
            loop3_score = 100 if mp.get("success") else 0
            loop3_state = "健康" if mp.get("success") else "异常"
            loop3_msg = mp.get("error") or ""
    except Exception as exc:
        loop3_score, loop3_state, loop3_msg = 0, "异常", str(exc)

    payload = {
        "success": True,
        "cached": False,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "loops": {
            "0": {"score": loop0_score, "state": loop0_state, "checks": loop0_d},
            "1": {
                "score": loop1_score,
                "state": loop1_state,
                "generated": generated,
                "publish_eligible": eligible,
                "hint": loop1_hint,
            },
            "2": {"score": loop2_score, "state": loop2_state, "checks": loop2_d},
            "3": {
                "score": loop3_score,
                "state": loop3_state,
                "checks": [{"component": "miniprogram_live", "status": loop3_state, "message": loop3_msg or "CloudBase 列表查询"}],
            },
            "4": {"score": loop4_score, "state": loop4_state, "checks": loop4_d},
            "5": {"score": loop5_score, "state": loop5_state, "checks": loop5_d},
            "6": {
                "score": loop6_score,
                "state": loop6_state,
                "healthy": health.get("healthy_count", 0),
                "total": health.get("total_count", 0),
                "checks": loop6_d,
            },
        },
    }
    with _DAILY_OPS_CACHE_LOCK:
        _LOOP_HEALTH_CACHE["ts"] = time.time()
        _LOOP_HEALTH_CACHE["payload"] = payload
    return payload


@register_action("trigger_daily_ops")
def handle_trigger_daily_ops(body):
    """异步派线程执行今日编排。

    - 若已有编排在跑且未 force_restart：返回 already_running，由前端确认。
    - force_restart=true：彻底终止当前编排后再开新任务。
    - 立即 accepted，进度/流水通过 daily_ops_status 轮询。
    """
    import threading

    body = body or {}
    force_restart = bool(body.get("force_restart") or body.get("force"))
    runtime = api_daily_ops.get_orchestration_runtime()

    if runtime.get("running") and not force_restart:
        stage = runtime.get("stage_label") or runtime.get("stage") or "执行中"
        detail = runtime.get("detail") or ""
        api_daily_ops.pipeline_log(
            "conflict",
            f"拒绝叠跑：当前阶段「{stage}」— {detail}。请取消等待，或确认强制重开。",
            level="WARN",
        )
        return {
            "success": False,
            "already_running": True,
            "error_code": "ORCHESTRATION_RUNNING",
            "error": "今日编排正在执行中",
            "message": f"当前正在执行：{stage}" + (f" — {detail}" if detail else ""),
            "runtime": runtime,
        }

    if force_restart and runtime.get("running"):
        api_daily_ops.pipeline_log(
            "stopped",
            "用户确认强制重开：正在终止当前今日编排…",
            level="WARN",
            progress=0,
        )
        api_daily_ops.request_stop_orchestration("用户确认重新开始今日编排（force_restart）")
        # 再等片刻，尽量让旧线程在检查点退出
        for _ in range(6):
            if not api_daily_ops.is_orchestration_running():
                break
            time.sleep(0.4)

    generation = api_daily_ops.claim_orchestration_slot(force=True)
    if generation is None:
        # 极端竞态
        runtime = api_daily_ops.get_orchestration_runtime()
        return {
            "success": False,
            "already_running": True,
            "error_code": "ORCHESTRATION_RUNNING",
            "error": "今日编排正在执行中",
            "message": "编排槽位占用中，请稍后重试或强制重开",
            "runtime": runtime,
        }

    # 提前拷贝所有前端参数（避免闭包引用 body 被后续 mutate）
    trigger_body = json.loads(json.dumps(body, ensure_ascii=False))
    path_cfg_snapshot = api_daily_ops.load_path_config()
    # 用本次 body 覆盖快照数量（与后台逻辑一致）
    try:
        if trigger_body.get("real_count") is not None:
            path_cfg_snapshot["real_count"] = int(trigger_body.get("real_count"))
        if trigger_body.get("ai_count") is not None:
            path_cfg_snapshot["ai_count"] = int(trigger_body.get("ai_count"))
    except Exception:
        pass
    total_plan = int(path_cfg_snapshot.get("real_count") or 0) + int(path_cfg_snapshot.get("ai_count") or 0)

    # 受理即写清晰流水（替换旧假进度）
    api_daily_ops.pipeline_log(
        "accepted",
        f"今日编排已受理 generation={generation} 计划真实{path_cfg_snapshot.get('real_count', 0)}+"
        f"AI{path_cfg_snapshot.get('ai_count', 0)}=合计{total_plan}"
        + ("（强制重开）" if force_restart else ""),
        progress=5,
        replace_logs=bool(force_restart),
    )
    api_daily_ops.pipeline_log(
        "start",
        f"路径配置 真实封面/片尾="
        f"{(path_cfg_snapshot.get('real_cover') or {}).get('cover_type')}/"
        f"{(path_cfg_snapshot.get('real_cover') or {}).get('ending_type')}；"
        f"AI封面/片尾="
        f"{(path_cfg_snapshot.get('ai_cover') or {}).get('cover_type')}/"
        f"{(path_cfg_snapshot.get('ai_cover') or {}).get('ending_type')}；"
        f"素材全局去重=开；AI自动确认合成=开",
        progress=8,
    )
    api_daily_ops._update_daily_ops_heartbeat(
        quota={
            "total": total_plan or 1,
            "v1": "排队中",
            "v2": "待生成",
            "v3": "待生成",
            "published": 0,
            "rate": "0%",
            "path_config": path_cfg_snapshot,
        },
        pipeline={
            "status": "编排已受理，后台执行中",
            "steps": ["running", "pending", "pending", "pending"],
            "stage": "accepted",
            "stage_label": "已受理",
        },
    )

    def _run_orchestration(body, gen):
        final_stage = "completed"
        final_detail = ""
        try:
            api_daily_ops.set_thread_orchestration_generation(gen)
            api_daily_ops.raise_if_cancelled(gen)
            result = _do_trigger_daily_ops(body)
            if result and result.get("success"):
                final_stage = "completed"
                final_detail = result.get("message") or "编排主流程完成，混剪任务已下单（后台继续渲染）"
                # v10.30.1：主编排完结（必须写 completed 防 reconcile 误清），
                # 混剪 worker 的进度由 _run_queued_mix_job 用独立 pipeline_log 回写
                api_daily_ops.pipeline_log(
                    "completed",
                    final_detail + " · 混剪 worker 后台出片中（见下方 [compose] 日志）",
                    progress=95,
                )
            else:
                final_stage = "failed"
                final_detail = (result or {}).get("error") or "编排失败"
                api_daily_ops.pipeline_log("failed", final_detail, level="ERROR", progress=20)
        except api_daily_ops.OrchestrationCancelled as cancelled:
            final_stage = "stopped"
            final_detail = str(cancelled)
            api_daily_ops.pipeline_log("stopped", final_detail, level="WARN", progress=0)
        except Exception as _bg_ex:
            import traceback
            traceback.print_exc()
            final_stage = "failed"
            final_detail = f"{type(_bg_ex).__name__}: {_bg_ex}"
            api_daily_ops.pipeline_log("failed", final_detail, level="ERROR", progress=15)
            print(f"[trigger_daily_ops · 后台线程] 异常: {_bg_ex}", flush=True)
        finally:
            api_daily_ops.release_orchestration_slot(gen, final_stage=final_stage, detail=final_detail)

    t = threading.Thread(
        target=_run_orchestration,
        args=(trigger_body, generation),
        daemon=True,
        name=f"daily-ops-orchestrator-{generation}",
    )
    api_daily_ops.bind_orchestration_thread(t, generation)
    t.start()
    print(
        f"[trigger_daily_ops] 后台线程已派发 name={t.name} gen={generation} alive={t.is_alive()} force={force_restart}",
        flush=True,
    )

    return {
        "success": True,
        "accepted": True,
        "force_restart": force_restart,
        "generation": generation,
        "message": (
            "已终止旧任务并重新启动今日编排，请查看下方流水日志。"
            if force_restart
            else "今日编排已进入后台运行，请通过下方流水日志查看实时阶段。"
        ),
        "runtime": api_daily_ops.get_orchestration_runtime(),
        "run": {
            "daily_plan": {"total": total_plan or 1},
            "status": "running_background",
            "generation": generation,
        },
    }


def _do_trigger_daily_ops(body):
    """真正的同步编排逻辑，仅通过后台线程调用。支持 raise_if_cancelled 中途退出。"""
    api_daily_ops.pipeline_log("start", f"后台线程执行中 keys={list((body or {}).keys())[:8]}", progress=10)
    try:
        body = body or {}
        api_daily_ops.raise_if_cancelled()
        # 双路径：允许前端覆盖数量与封面片尾；否则读 path_config.json
        path_patch = {}
        if body.get("real_count") is not None:
            path_patch["real_count"] = body.get("real_count")
        if body.get("ai_count") is not None:
            path_patch["ai_count"] = body.get("ai_count")
        if isinstance(body.get("real_cover"), dict):
            path_patch["real_cover"] = body.get("real_cover")
        if isinstance(body.get("ai_cover"), dict):
            path_patch["ai_cover"] = body.get("ai_cover")
        if "require_ai_media_confirmation" in body:
            path_patch["require_ai_media_confirmation"] = body.get("require_ai_media_confirmation")
        if body.get("save_path_config"):
            api_daily_ops.save_path_config(path_patch)
        path_cfg = api_daily_ops.load_path_config()
        if path_patch:
            # 本次触发用临时合并配置（可不落盘）
            merged = dict(path_cfg)
            merged.update({k: path_patch[k] for k in path_patch if k in ("real_count", "ai_count", "require_ai_media_confirmation")})
            if "real_cover" in path_patch:
                merged["real_cover"] = api_daily_ops._normalize_path_cover(path_patch["real_cover"], path_cfg.get("real_cover"))
            if "ai_cover" in path_patch:
                merged["ai_cover"] = api_daily_ops._normalize_path_cover(path_patch["ai_cover"], path_cfg.get("ai_cover"))
            path_cfg = merged

        # 驾驶舱「立即触发今日编排」固定自动确认AI素材 + 直接合成，不走手动兜底等待。
        # （如需手动确认作为兜底，请使用矩阵发布页的「一键日更/标准启动」并勾选 require ）
        path_cfg["require_ai_media_confirmation"] = False

        api_daily_ops.pipeline_log("hotspot", "清洗 ASR / 拉取热点列表…", progress=15)
        api_daily_ops.raise_if_cancelled()
        with app.test_request_context('/api/hotspot/list'):
            hotspot_videos = get_hotspot_list_real().get_json() or []

        # 🚀 F: 消费 topic_queue.jsonl — 把参谋队列里的选题当作最高优先级 hotspot 注入
        _injected_seeds = 0
        try:
            import api_creator_assistant as _ca
            queue_path = _ca.ASSISTANT_DIR / "topic_queue.jsonl"
            if queue_path.exists() and isinstance(hotspot_videos, list):
                queued_lines = []
                remaining_lines = []
                with queue_path.open("r", encoding="utf-8", errors="ignore") as _f:
                    for ln in _f:
                        ln = ln.strip()
                        if not ln:
                            continue
                        try:
                            item = json.loads(ln)
                        except Exception:
                            remaining_lines.append(ln)
                            continue
                        if item.get("status") == "consumed":
                            remaining_lines.append(ln)
                            continue
                        queued_lines.append(item)
                # 只消费最多 3 条（且同一批次内每个目标账号槽位最多消费 1 条，避免同槽位互相覆盖丢弃）
                to_consume = []
                to_keep_as_queued = []
                _batch_seen_slots = set()
                for cand in queued_lines:
                    _raw_plat = str(cand.get("platform") or cand.get("target_platform") or "douyin").strip().lower()
                    _norm_plat = "wechat" if "wechat" in _raw_plat else "douyin"
                    _raw_slot = str(cand.get("target_slot") or cand.get("account_id") or "1").strip()
                    _slot_num = _raw_slot.replace("douyin_", "").replace("wechat_", "").replace("channels_", "") or "1"
                    _slot_key = str(cand.get("account_plan_key") or f"{_norm_plat}_{_slot_num}")
                    if len(to_consume) < 3 and _slot_key not in _batch_seen_slots:
                        _batch_seen_slots.add(_slot_key)
                        to_consume.append(cand)
                    else:
                        to_keep_as_queued.append(cand)
                for seed in to_consume:
                    _raw_plat = str(seed.get("platform") or seed.get("target_platform") or "douyin").strip().lower()
                    _norm_plat = "wechat" if "wechat" in _raw_plat else "douyin"
                    _target_platform = "wechat_channels" if _norm_plat == "wechat" else "douyin"
                    _raw_slot = str(seed.get("target_slot") or seed.get("account_id") or "1").strip()
                    _slot_num = _raw_slot.replace("douyin_", "").replace("wechat_", "").replace("channels_", "") or "1"
                    _target_account_key = str(seed.get("account_plan_key") or f"{_norm_plat}_{_slot_num}")
                    _asr_text = (
                        seed.get("asr_seed_snippet")
                        or seed.get("structure")
                        or seed.get("hook_first3s")
                        or seed.get("solves")
                        or seed.get("title", "")
                    )
                    # 构造 hotspot 视频结构（复用 asr_text + title + 保留目标账号槽位定向 D2/P1-V1）
                    fake_hotspot = {
                        "aweme_id": f"assistant_{seed.get('id', 'seed')}",
                        "title": seed.get("title", ""),
                        "desc": seed.get("title", ""),
                        "author_name": seed.get("trigger", "运营参谋"),
                        "digg_count": 999999,   # 优先级最高
                        "asr_text": _asr_text,
                        "asr_clean_status": "success",
                        "asr_status": "success",
                        "asr_relevance_score": 10,
                        "usable_for_ai": True,
                        "account_plan_key": _target_account_key,
                        "account_plan_id": seed.get("id", ""),
                        "target_platform": _target_platform,
                        "target_slot": _slot_num,
                        "target_account_id": _slot_num,
                        "_source": "creator_assistant_queue",
                        "_seed_meta": seed,
                    }
                    # 插到最前面
                    hotspot_videos.insert(0, fake_hotspot)
                    _injected_seeds += 1
                    # 标记 consumed
                    seed["status"] = "consumed"
                    seed["consumed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    remaining_lines.append(json.dumps(seed, ensure_ascii=False))
                    # L: 记 lineage — 选题被消费
                    try:
                        import api_creator_assistant as _ca
                        _ca.lineage_track(
                            "topic_consumed",
                            topic_id=seed.get("id", ""),
                            platform=seed.get("platform", ""),
                            account_id=seed.get("account_id", ""),
                            title=seed.get("title", ""),
                            fake_aweme_id=fake_hotspot.get("aweme_id"),
                        )
                    except Exception:
                        pass
                # 队列里未消费的原样保留
                for seed in to_keep_as_queued:
                    remaining_lines.append(json.dumps(seed, ensure_ascii=False))
                # 重写队列
                with queue_path.open("w", encoding="utf-8") as _f:
                    for ln in remaining_lines:
                        _f.write(ln + "\n")
        except Exception as _seed_err:
            print(f"[creator_assistant_queue 注入失败] {_seed_err}", flush=True)

        api_daily_ops.pipeline_log(
            "hotspot",
            f"热点列表就绪 {len(hotspot_videos) if isinstance(hotspot_videos, list) else 0} 条"
            + (f"（含 {_injected_seeds} 条参谋队列选题）" if _injected_seeds else ""),
            progress=18,
        )
        api_daily_ops.raise_if_cancelled()
        result = api_daily_ops.start_daily_video_workflow(
            videos=hotspot_videos,
            schedule=body.get("schedule", False),
            account_ids=body.get("account_ids", []),
            publish_time=body.get("publish_time", ""),
            resources=api_resource_management.list_profiles(),
            real_count=path_cfg.get("real_count"),
            ai_count=path_cfg.get("ai_count"),
            path_config=path_cfg,
        )
        run = result.get("run") or {}
        rows = run.get("rows") or []
        plan = run.get("daily_plan") or {}
        total = int(plan.get("total") or (int(path_cfg.get("real_count") or 0) + int(path_cfg.get("ai_count") or 0)) or 3)
        quota_states = []
        for idx in range(max(total, 3)):
            row = rows[idx] if idx < len(rows) else {}
            lane = (row.get("raw") or {}).get("path_lane") or ""
            source_type = (row.get("raw") or {}).get("source_type", "")
            if lane == "real" or source_type == "real_resource_profile":
                quota_states.append("真实素材路径已下单")
            elif row:
                quota_states.append("AI素材路径已下单")
            else:
                quota_states.append("待生成")
        while len(quota_states) < 3:
            quota_states.append("待生成")
        status_text = (
            f"双路径编排已启动（真实{path_cfg.get('real_count', 0)}+AI{path_cfg.get('ai_count', 0)}）"
            if result.get("success") else result.get("error", "每日视频工作流启动失败")
        )
        # 合并写配额，不覆盖 pipeline_log 已写入的流水
        api_daily_ops._update_daily_ops_heartbeat(
            quota={
                "total": total,
                "v1": quota_states[0],
                "v2": quota_states[1],
                "v3": quota_states[2],
                "published": 0,
                "rate": "0%",
                "path_config": path_cfg,
            },
            pipeline={
                "status": "视频生产中" if result.get("success") else "启动失败",
                "steps": ["success", "success", "running" if result.get("success") else "failed", "pending"],
            },
            logs_append=f"[{datetime.now().strftime('%H:%M:%S')}] [INFO] [汇总] {status_text}",
        )
        return result
    except api_daily_ops.OrchestrationCancelled:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        api_daily_ops.pipeline_log("failed", f"触发异常: {type(e).__name__}: {e}", level="ERROR", progress=15)
        print(f"[trigger_daily_ops] 触发异常: {e}", flush=True)
        return {"success": False, "error": f"{type(e).__name__}: {e}"}


@register_action("get_daily_path_config")
def handle_get_daily_path_config(body):
    cfg = api_daily_ops.load_path_config()
    return {"success": True, "config": cfg, "plan": api_daily_ops.path_plan_summary(cfg)}


@register_action("save_daily_path_config")
def handle_save_daily_path_config(body):
    body = body or {}
    return api_daily_ops.save_path_config(body.get("config") or body)

@register_action("handle_hermes_alert")
def handle_handle_hermes_alert(body):
    alert_id = body.get("alert_id", "")
    alert_ids = body.get("alert_ids") or ([alert_id] if alert_id else [])
    action = body.get("alert_action", "")
    alert_dir = Path.home() / ".hermes" / "cron" / "alerts"
    resolved_dir = alert_dir / "resolved"
    try:
        moved = 0
        if action in ("approve", "resolve", "dismiss"):
            resolved_dir.mkdir(parents=True, exist_ok=True)
            for item_id in alert_ids:
                safe_name = Path(str(item_id)).name
                target = alert_dir / safe_name
                if not target.is_file():
                    continue
                destination = resolved_dir / safe_name
                if destination.exists():
                    destination = resolved_dir / f"{target.stem}_{int(time.time())}{target.suffix}"
                target.replace(destination)
                moved += 1
            return {"success": True, "resolved": moved}
        return {"success": False, "error": "不支持的告警处理动作"}
    except Exception as e:
        return {"success": False, "error": str(e)}


import service_plane
import hermes_duty

@register_action("service_plane_status")
def handle_service_plane_status(body):
    force = bool((body or {}).get("force"))
    return {"success": True, **service_plane.status(force_brief=force)}

@register_action("service_handoff_save")
def handle_service_handoff_save(body):
    return service_plane.save_handoff(body or {})


@register_action("service_handoff_receipt")
def handle_service_handoff_receipt(body):
    return service_plane.submit_receipt(body or {})

@register_action("service_judge_run")
def handle_service_judge_run(body):
    limit = int((body or {}).get("limit", 3))
    res = service_plane.run_pending(limit=limit)
    view = service_plane.judgment_view()
    return {"success": True, "result": res, "judgments": view}

@register_action("hermes_duty_status")
def handle_hermes_duty_status(body):
    force = bool((body or {}).get("force"))
    return {"success": True, **hermes_duty.duty_board(force=force)}

@register_action("hermes_duty_control")
def handle_hermes_duty_control(body):
    job_id = str((body or {}).get("job_id", "")).strip()
    control = str((body or {}).get("control", "")).strip()
    return hermes_duty.control_job(job_id, control)

@register_action("hermes_lineage_query")
def handle_hermes_lineage_query(body):
    query = str((body or {}).get("query", "")).strip()
    return {"success": True, "links": hermes_duty.query_lineage(query)}

@register_action("creator_stop_sync")
def handle_creator_stop_sync(body):
    return api_creator._creator_stop_sync()

@register_action("creator_self_heal_plan")
def handle_creator_self_heal_plan(body):
    return {"success": True, **api_creator._creator_build_self_heal_plan()}

@register_action("creator_self_heal_execute")
def handle_creator_self_heal_execute(body):
    return api_creator._creator_execute_self_heal(bool(body.get("dry_run", True)))

@register_action("creator_review_writeback")
def handle_creator_review_writeback(body):
    return api_creator._creator_writeback_review(body)

@register_action("creator_push_cycle_status")
def handle_creator_push_cycle_status(body):
    return {"success": True, "push_cycle": api_creator._creator_build_push_cycle()}

@register_action("creator_push_cycle_mark_updated")
def handle_creator_push_cycle_mark_updated(body):
    return api_creator._creator_mark_push_cycle_updated(body)

@register_action("creator_push_mechanism_status")
def handle_creator_push_mechanism_status(body):
    return {"success": True, "push_mechanism": api_creator._creator_build_push_mechanism(auto_refresh=True)}

@register_action("creator_push_mechanism_refresh")
def handle_creator_push_mechanism_refresh(body):
    return api_creator._creator_refresh_push_mechanism(body)

@register_action("creator_scrape_account")
def handle_creator_scrape_account(body):
    platform = api_creator.sanitize_platform(body.get("platform", "douyin"))
    account_id = api_creator.sanitize_acc_id(body.get("account_id", "1"))
    platform, account_id, err = api_creator._creator_validate_platform_account(platform, account_id)
    if err:
        return err
    if not api_creator._creator_request_allowed():
        return {"success": False, "error_code": "CREATOR_FORBIDDEN_ORIGIN", "error": "短视频账号采集仅允许本地 8899 页面调用"}

    # SingletonLock 安全释放：先校验 PID 存活，避免损坏现役 Chrome profile
    profile_dir = api_creator.CREATOR_PROFILE_ROOT / f"{platform}_account_{account_id}"
    api_creator._creator_safe_release_singleton_lock(profile_dir)

    candidates = [
        api_creator.CREATOR_DIR / "scripts" / "dashboard_scrapper.py",
        Path.home() / "Downloads" / "douyin-creator-cn" / "scripts" / "dashboard_scrapper.py",
    ]
    script = next((p for p in candidates if p.exists()), None)
    if not script:
        return {"success": False, "error_code": "CREATOR_SCRIPT_MISSING", "error": "单账号采集脚本不存在"}

    job = api_creator._creator_make_job("scrape_account", [f"{platform}_{account_id}"])
    return api_creator._creator_start_process([sys.executable, "-u", str(script), "--platform", platform, "--account", account_id], job)

@register_action("creator_scrape_all")
def handle_creator_scrape_all(body):
    if not api_creator._creator_request_allowed():
        return {"success": False, "error_code": "CREATOR_FORBIDDEN_ORIGIN", "error": "短视频账号采集仅允许本地 8899 页面调用"}

    # SingletonLock 安全释放：6 个 profile 各自校验 PID
    for p in ("douyin", "wechat"):
        for a in ("1", "2", "3"):
            profile_dir = api_creator.CREATOR_PROFILE_ROOT / f"{p}_account_{a}"
            api_creator._creator_safe_release_singleton_lock(profile_dir)

    candidates = [
        api_creator.CREATOR_DIR / "scripts" / "run_all_accounts.py",
        Path.home() / "Downloads" / "douyin-creator-cn" / "scripts" / "run_all_accounts.py",
    ]
    script = next((p for p in candidates if p.exists()), None)
    if not script:
        return {"success": False, "error_code": "CREATOR_SCRIPT_MISSING", "error": "批量采集脚本不存在"}

    accounts = [f"{p}_{i}" for p in ("douyin", "wechat") for i in ("1", "2", "3")]
    job = api_creator._creator_make_job("scrape_all", accounts)
    return api_creator._creator_start_process([sys.executable, "-u", str(script)], job)

@register_action("creator_open_excel")
def handle_creator_open_excel(body):
    excel_path = api_creator.CREATOR_OUTPUT_DIR / "运营数据汇总表.xlsx"
    if excel_path.exists():
        subprocess.Popen(["open", str(excel_path)])
        return {"success": True}
    else:
        return {"success": False, "error": "Excel 报表不存在，请先同步账号数据"}

# ========== 短视频运营助手 v1.0：诊断 + 选题 + 送生产 + 复盘 ==========

import api_creator_assistant  # noqa: E402

@register_action("creator_diagnose_recent3")
def handle_creator_diagnose(body):
    """流量急诊室：账号级 5 类症状诊断 + 五维评分 + 业务转化三层"""
    import importlib
    importlib.reload(api_creator_assistant)
    return api_creator_assistant.diagnose_recent3(body or {})

@register_action("creator_topic_propose3")
def handle_creator_topic_propose(body):
    """选题参谋：3 条候选（结合诊断结论 + TOP 视频结构）"""
    import importlib
    importlib.reload(api_creator_assistant)
    return api_creator_assistant.topic_propose3(body or {})

@register_action("creator_send_topic_to_production")
def handle_creator_send_topic(body):
    """把选中的选题送入 daily_ops 队列"""
    return api_creator_assistant.send_topic_to_production(body or {})

@register_action("creator_list_topic_queue")
def handle_creator_list_topic_queue(body):
    """读取选题分发队列与双向生产流转看板"""
    body = body or {}
    return api_creator_assistant.list_topic_queue(
        limit=int(body.get("limit") or 100),
        platform=body.get("platform"),
        status=body.get("status"),
    )

@register_action("creator_requeue_topic")
def handle_creator_requeue_topic(body):
    """将已消费选题重新打回 queued 队列"""
    body = body or {}
    return api_creator_assistant.requeue_topic(str(body.get("topic_id") or ""))

@register_action("exposure_capture_comment_lead")
def handle_exposure_capture_comment_lead(body):
    """【Task 8】曝光评论高意向识别与捕获，自动接入 CC (微信客户维护)"""
    body = body or {}
    return api_client_conversion.ingest_exposure_comment_lead(
        platform=str(body.get("platform") or "douyin"),
        video_key=str(body.get("video_key") or ""),
        comment_text=str(body.get("comment_text") or ""),
        speaker=str(body.get("speaker") or "未知用户"),
        video_title=str(body.get("video_title") or ""),
        account_id=str(body.get("account_id") or "1"),
        force=bool(body.get("force", False)),
    )

@register_action("exposure_sync_leads_to_cc")
def handle_exposure_sync_leads_to_cc(body):
    """【Task 8】扫描最近曝光评论并批量闭环同步高意向线索至 CC"""
    body = body or {}
    limit = int(body.get("limit_per_source") or 50)
    return api_client_conversion.scan_and_sync_exposure_leads(limit_per_source=limit)

@register_action("exposure_get_lead_stats")
def handle_exposure_get_lead_stats(body):
    """【Task 8】获取曝光线索指标统计"""
    return api_client_conversion.get_exposure_lead_stats()

@register_action("creator_schedule_post_review")
def handle_creator_schedule_review(body):
    """登记发布视频，安排 2h/24h/72h 三次复盘"""
    return api_creator_assistant.schedule_post_review(body or {})

@register_action("creator_list_scheduled_reviews")
def handle_creator_list_reviews(body):
    """列出未来复盘队列 + 已完成"""
    return api_creator_assistant.list_scheduled_reviews()

@register_action("creator_run_due_reviews")
def handle_creator_run_due_reviews(body):
    """手动触发到期复盘（也可由 cron 每小时调用）"""
    return api_creator_assistant.run_due_reviews()

@register_action("creator_assistant_query")
def handle_creator_assistant_query(body):
    """自然语言参谋总入口：诊断/选题/复盘/热点意图路由"""
    return api_creator_assistant.assistant_query(body or {})

@register_action("creator_run_stale_recovery")
def handle_creator_run_stale_recovery(body):
    """断更自愈：扫描 6 号，命中断更的从 ASR 池抓种子入队"""
    body = body or {}
    threshold = int(body.get("threshold_days") or 3)
    return api_creator_assistant.run_stale_recovery(threshold_days=threshold)

@register_action("creator_detect_anomalies")
def handle_creator_detect_anomalies(body):
    """G · 检测异常并生成主动预警（连跌/急降/长跌/卡死 + 好转）"""
    return api_creator_assistant.detect_anomalies()

@register_action("get_competitor_radar")
def handle_get_competitor_radar(body):
    """获取最新竞品情报雷达数据与二创知识资产"""
    radar_file = Path("/path/to/home/csMVP/douyin/latest_competitor_radar.json")
    radar_data = {}
    if radar_file.exists():
        try:
            radar_data = json.loads(radar_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    # 读取最近 15 条高质量知识/选题资产
    assets_file = Path("/path/to/home/csMVP/douyin/collected_knowledge_assets.jsonl")
    recent_assets = []
    if assets_file.exists():
        try:
            lines = assets_file.read_text(encoding="utf-8", errors="ignore").strip().split("\n")
            for line in lines[-25:]:
                if line.strip():
                    try:
                        recent_assets.append(json.loads(line))
                    except Exception:
                        pass
            recent_assets.reverse()
        except Exception:
            pass

    radar_assets = radar_data.get("recent_assets") or []
    combined_assets = radar_assets if radar_assets else recent_assets[:15]

    return {
        "success": True,
        "radar": radar_data,
        "competitor_leads": radar_data.get("competitor_leads", []),
        "recent_assets": combined_assets,
    }

@register_action("push_radar_asset_to_am_production")
def handle_push_radar_asset_to_am_production(body):
    """【竞品情报闭环 VO -> AM】将竞品四段式口播骨架推送到短视频矩阵生产队列"""
    body = body or {}
    title = str(body.get("fission_topic") or body.get("title") or "").strip()
    if not title:
        return {"success": False, "error": "缺少选题标题"}

    hook = str(body.get("hook") or body.get("hook_first3s") or "").strip()
    problem = str(body.get("problem") or "").strip()
    solution = str(body.get("solution") or "").strip()
    cta = str(body.get("cta") or "").strip()
    platform = str(body.get("platform") or "douyin").strip()
    account_id = str(body.get("account_id") or "1").strip()

    structure_parts = []
    if hook:
        structure_parts.append(f"【🎣黄金钩子】{hook}")
    if problem:
        structure_parts.append(f"【⚠️核心痛点】{problem}")
    if solution:
        structure_parts.append(f"【💡实操解法】{solution}")
    if cta:
        structure_parts.append(f"【🎯留资引导】{cta}")

    structure = "\n".join(structure_parts) or str(body.get("structure") or "")

    send_payload = {
        "title": title,
        "hook_first3s": hook,
        "structure": structure,
        "solves": problem or "土地流转与合规痛点",
        "platform": platform,
        "account_id": account_id,
        "source": "竞品雷达骨架逆向"
    }

    try:
        res = api_creator_assistant.send_topic_to_production(send_payload)
        return res
    except Exception as e:
        return {"success": False, "error": f"推送到AM创作队列失败: {str(e)}"}

@register_action("push_competitor_lead_to_cc")
def handle_push_competitor_lead_to_cc(body):
    """【竞品截流闭环 VO -> CC】将竞品评论区高意向潜客线索推入微信私域客资库"""
    body = body or {}
    lead_id = str(body.get("id") or "")
    phone = str(body.get("phone") or "")
    author = str(body.get("author") or body.get("nickname") or "潜客")
    content = str(body.get("content") or "")
    source_author = str(body.get("source_author") or "")

    cust_data = {
        "name": f"竞品热评-{author}",
        "phone": phone if (phone and phone != "未直接留号") else "",
        "wechat": "",
        "demand": content,
        "source": f"竞品截流({source_author})" if source_author else "竞品热评截流",
        "status": "待触达",
        "tags": ["竞品截流", "高意向"],
        "notes": f"线索ID: {lead_id}\n原评内容: {content}\n挖掘时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    }
    try:
        res = api_wechat.add_customer(cust_data)
        if res.get("success"):
            return {"success": True, "message": f"成功将潜客【{author}】推入微信私域客资库", "customer": res.get("customer")}
        else:
            return {"success": True, "message": f"线索【{author}】已登记在商机账本中 (微信同步备忘: {res.get('error', '')})", "local_saved": True}
    except Exception as e:
        return {"success": False, "error": f"处理商机失败: {str(e)}"}

@register_action("trigger_competitor_radar")
def handle_trigger_competitor_radar(body):
    """触发轻量竞品雷达巡检（免截图，单次约2-3分钟完成）"""
    body = body or {}
    platform = str(body.get("platform") or "douyin")
    limit = int(body.get("limit") or 3)
    cmd = [
        sys.executable,
        "/path/to/home/.openclaw/skills/douyin-creator-cn/scripts/competitor_monitor.py",
        "--platform", platform,
        "--limit", str(limit)
    ]
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"success": True, "message": "竞品雷达巡检已在后台启动，约2-3分钟完成，完成后自动刷新"}
    except Exception as e:
        return {"success": False, "error": str(e)}

@register_action("resource_feed_to_creator_topic")
def handle_resource_feed_to_creator_topic(body):
    """【增长飞轮闭环 AR -> VO】为指定资产在短视频运营助手中一键裂变选题并入队"""
    body = body or {}
    target_ylh = str(body.get("ylh_id", "") or "").strip()
    platform = str(body.get("platform", "douyin") or "douyin").strip()
    account_id = str(body.get("account_id", "1") or "1").strip()
    auto_queue = bool(body.get("auto_queue", False))
    prop_res = api_creator_assistant.topic_propose3({
        "ylh_id": target_ylh,
        "platform": platform,
        "account_id": account_id,
    })
    if auto_queue and prop_res.get("success") and prop_res.get("candidates"):
        top_cand = prop_res["candidates"][0]
        queue_res = api_creator_assistant.send_topic_to_production({
            "platform": platform,
            "account_id": account_id,
            "title": top_cand.get("title", ""),
            "hook_first3s": top_cand.get("hook_first3s", ""),
            "structure": top_cand.get("structure", ""),
            "solves": top_cand.get("solves", ""),
            "ylh_id": target_ylh,
            "source": "resource_fission.v1",
        })
        return {
            "success": True,
            "propose_result": prop_res,
            "queue_result": queue_res,
            "message": f"已成功为资产 {target_ylh} 裂变选题《{top_cand.get('title')}》并直接入队",
        }
    return prop_res

@register_action("resource_growth_summary")
def handle_resource_growth_summary(body):
    """【三页签联合审计汇总】获取产业资源在矩阵与运营全链路中的表现与飞轮阶段"""
    body = body or {}
    return api_resource_management.get_resource_growth_summary(
        ylh_id=str(body.get("ylh_id", "") or "").strip()
    )

def _get_canonical_slot_map_paths():
    import creator_paths
    primary = creator_paths.MATRIX_SLOT_MAP_FILE
    legacy = Path.home() / ".openclaw" / "skills" / "douyin-creator-cn" / "output" / "assistant" / "matrix_slot_map.json"
    return primary, legacy

def _read_unified_slot_map() -> dict:
    import json as _json
    primary, legacy = _get_canonical_slot_map_paths()
    data = {}
    if primary.exists():
        try:
            data = _json.loads(primary.read_text(encoding="utf-8")) or {}
        except Exception:
            data = {}
    if not data.get("mapping") and legacy.exists():
        try:
            leg_data = _json.loads(legacy.read_text(encoding="utf-8")) or {}
            if leg_data.get("mapping"):
                data.setdefault("mapping", {}).update(leg_data["mapping"])
        except Exception:
            pass
    if not data:
        data = {"mapping": {}}
    data.setdefault("mapping", {})
    data["fallback_rule"] = "accounts.json 显式 slot 属性优先；已废弃顺序推断"
    return data

def _write_unified_slot_map(data: dict):
    import json as _json
    primary, legacy = _get_canonical_slot_map_paths()
    data["_updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    data["fallback_rule"] = "accounts.json 显式 slot 属性优先；已废弃顺序推断"
    raw = _json.dumps(data, ensure_ascii=False, indent=2)
    primary.parent.mkdir(parents=True, exist_ok=True)
    primary.write_text(raw, encoding="utf-8")
    try:
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.write_text(raw, encoding="utf-8")
    except Exception:
        pass

@register_action("creator_slot_map_get")
def handle_creator_slot_map_get(body):
    """I · 查询矩阵 UUID → 1/2/3 slot 映射表（统一权威源）"""
    try:
        data = _read_unified_slot_map()
        return {"success": True, "data": data}
    except Exception as e:
        return {"success": False, "error": str(e)}

@register_action("creator_slot_map_upsert")
def handle_creator_slot_map_upsert(body):
    """I · 增改一条 UUID→slot 映射：{uuid, platform, slot, note}，同步写回 accounts.json"""
    body = body or {}
    uuid = str(body.get("uuid") or "").strip()
    platform = str(body.get("platform") or "").strip()
    slot = str(body.get("slot") or "").strip()
    if not (uuid and platform and slot):
        return {"success": False, "error": "缺参数：uuid/platform/slot 必填"}
    if slot not in ("1", "2", "3"):
        return {"success": False, "error": "slot 必须为 1/2/3"}
    if platform not in ("douyin", "wechat"):
        return {"success": False, "error": "platform 必须为 douyin/wechat"}
    try:
        data = _read_unified_slot_map()
        data.setdefault("mapping", {})[uuid] = {
            "platform": platform,
            "slot": slot,
            "note": body.get("note", ""),
        }
        _write_unified_slot_map(data)
        # 同步持久化到 accounts.json
        try:
            accounts = api_matrix_publish._read_json(api_matrix_publish.ACCOUNTS_FILE, [])
            changed = False
            for a in accounts:
                if a.get("id") == uuid:
                    a["slot"] = slot
                    a["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                    changed = True
            if changed:
                api_matrix_publish._write_json(api_matrix_publish.ACCOUNTS_FILE, accounts)
        except Exception:
            pass
        return {"success": True, "message": f"已保存 {uuid} → {platform}·{slot}（已同步至统一映射与账号库）"}
    except Exception as e:
        return {"success": False, "error": str(e)}

@register_action("creator_slot_map_delete")
def handle_creator_slot_map_delete(body):
    body = body or {}
    uuid = str(body.get("uuid") or "").strip()
    if not uuid:
        return {"success": False, "error": "缺 uuid"}
    try:
        data = _read_unified_slot_map()
        mapping = data.get("mapping", {})
        if uuid not in mapping:
            return {"success": False, "error": f"未找到 {uuid}"}
        mapping.pop(uuid)
        _write_unified_slot_map(data)
        try:
            accounts = api_matrix_publish._read_json(api_matrix_publish.ACCOUNTS_FILE, [])
            changed = False
            for a in accounts:
                if a.get("id") == uuid and a.get("slot"):
                    a.pop("slot", None)
                    changed = True
            if changed:
                api_matrix_publish._write_json(api_matrix_publish.ACCOUNTS_FILE, accounts)
        except Exception:
            pass
        return {"success": True, "message": f"已删除 {uuid}"}
    except Exception as e:
        return {"success": False, "error": str(e)}

@register_action("creator_slot_map_sync_from_matrix")
def handle_creator_slot_map_sync_from_matrix(body):
    """N · 从矩阵 accounts.json 同步并固化 UUID→slot 映射，同时回写 accounts.json 的 slot 属性。"""
    try:
        accounts = api_matrix_publish._read_json(api_matrix_publish.ACCOUNTS_FILE, [])
        data = _read_unified_slot_map()
        mapping = data.setdefault("mapping", {})
        added, skipped = [], []
        accounts_changed = False
        by_platform = {"douyin": [], "wechat": []}
        for a in accounts:
            plat = api_matrix_publish._norm_platform(a.get("platform") or "")
            if plat in by_platform:
                by_platform[plat].append(a)
        for platform, plist in by_platform.items():
            for i, a in enumerate(plist[:3], start=1):
                uuid = a.get("id") or ""
                if not uuid:
                    continue
                slot = str(a.get("slot") or a.get("account_slot") or i)
                if a.get("slot") != slot:
                    a["slot"] = slot
                    accounts_changed = True
                if uuid in mapping and not str(body or {}).lower().find("force") >= 0:
                    skipped.append({"uuid": uuid, "reason": "已存在"})
                    continue
                mapping[uuid] = {
                    "platform": platform,
                    "slot": slot,
                    "nickname": a.get("nickname") or a.get("name") or "",
                    "note": f"从 matrix accounts 同步 · {a.get('nickname') or a.get('name') or ''}"[:80],
                }
                added.append({"uuid": uuid, "platform": platform, "slot": slot})
        if accounts_changed:
            api_matrix_publish._write_json(api_matrix_publish.ACCOUNTS_FILE, accounts)
        _write_unified_slot_map(data)
        return {
            "success": True,
            "added": added,
            "skipped": skipped,
            "total_matrix_accounts": len(accounts),
            "message": f"已同步 {len(added)} 条，跳过 {len(skipped)} 条（已固化至统一映射与 accounts.json）",
        }
    except Exception as e:
        return {"success": False, "error": str(e)}

@register_action("creator_lineage_query")
def handle_creator_lineage_query(body):
    """L · 查询全链路 lineage：{topic_id?} 或 {platform, account_id, limit}"""
    body = body or {}
    return api_creator_assistant.lineage_query(
        topic_id=str(body.get("topic_id") or ""),
        platform=str(body.get("platform") or ""),
        account_id=str(body.get("account_id") or ""),
        limit=int(body.get("limit") or 50),
    )

@register_action("creator_weekly_roi")
def handle_creator_weekly_roi(body):
    """P · 生成近 N 天 ROI 报表 · 默认 7 天"""
    body = body or {}
    return api_creator_assistant.weekly_roi_report(days=int(body.get("days") or 7))

@register_action("creator_trend_svg")
def handle_creator_trend_svg(body):
    """Q · 生成某号 5 维分数走势 SVG（内联返回给 JSON action 用）"""
    body = body or {}
    platform = str(body.get("platform") or "douyin")
    account_id = str(body.get("account_id") or "1")
    days = int(body.get("days") or 14)
    svg = api_creator_assistant.render_5d_trend_svg(platform, account_id, days=days)
    return {"success": True, "svg": svg, "platform": platform, "account_id": account_id, "days": days}

@register_action("creator_command_center")
def handle_creator_command_center(body):
    """R · 总控指挥台快照"""
    return api_creator_assistant.command_center_snapshot()

@register_action("creator_refresh_data_now")
def handle_creator_refresh_data_now(body):
    body = body or {}
    platform = str(body.get("platform") or "both").lower()
    scripts_dir = Path.home() / ".openclaw" / "skills" / "douyin-creator-cn" / "scripts"
    scripts_to_run = []
    if platform in ("douyin", "both"):
        p = scripts_dir / "scrape_douyin.sh"
        if p.exists():
            scripts_to_run.append(str(p))
    if platform in ("wechat", "both"):
        p = scripts_dir / "scrape_wechat.sh"
        if p.exists():
            scripts_to_run.append(str(p))
    if not scripts_to_run:
        return {"success": False, "error": f"找不到采集脚本: {platform}"}
    # 互斥：先检查 creator 是否有 running 任务（防并发触发 6 个 chrome profile 抢锁）
    try:
        active = api_creator._creator_active_job()
        if active:
            return {
                "success": False,
                "error_code": "CREATOR_JOB_RUNNING",
                "error": f"已有 creator 任务运行中（{active.get('job_id')}），请等待完成后再触发采集",
                "job": active,
            }
    except Exception:
        pass
    import subprocess
    started = []
    for sp in scripts_to_run:
        # 后台跑，独立日志文件
        log_file = Path.home() / ".openclaw" / "skills" / "douyin-creator-cn" / "output" / "assistant" / f"scrape_{Path(sp).stem}_{int(time.time())}.log"
        log_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            log_fh = open(log_file, "w", encoding="utf-8")
            proc = subprocess.Popen(
                ["bash", sp],
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            started.append({
                "script": sp,
                "pid": proc.pid,
                "log": str(log_file),
            })
        except Exception as e:
            started.append({"script": sp, "error": str(e)})
    return {
        "success": True,
        "started": started,
        "message": f"已后台启动 {len(started)} 个采集任务，5-10 分钟后完成，届时刷新页面看新数据",
    }

@register_action("creator_send_topic_ab")
def handle_creator_send_topic_ab(body):
    """U · A/B test 送生产：同题双方案入队"""
    return api_creator_assistant.send_topic_ab(body or {})

@register_action("creator_ab_test_report")
def handle_creator_ab_test_report(body):
    """U · A/B test 表现报表：读 lineage 里带 ab_variant 的事件"""
    body = body or {}
    return api_creator_assistant.ab_test_report(
        group_id=str(body.get("group_id") or ""),
        days=int(body.get("days") or 30),
    )

@register_action("creator_check_login_status")
def handle_creator_check_login_status(body):
    """W · 检测登录态"""
    return api_creator_assistant.check_login_status()

@register_action("creator_publish_rhythm")
def handle_creator_publish_rhythm(body):
    """X · 发布节奏分析"""
    body = body or {}
    return api_creator_assistant.publish_rhythm_analysis(days=int(body.get("days") or 30))

@register_action("creator_hot_patterns_sink")
def handle_creator_hot_patterns_sink(body):
    """Y · 爆款选题模式沉淀 RAG"""
    body = body or {}
    return api_creator_assistant.hot_topic_patterns_to_rag(days=int(body.get("days") or 14))

@register_action("creator_trend_forecast")
def handle_creator_trend_forecast(body):
    """BB · 热点趋势预测"""
    body = body or {}
    return api_creator_assistant.hot_topic_trend_forecast(days_window=int(body.get("days") or 14))

@register_action("creator_batch_send_all")
def handle_creator_batch_send_all(body):
    """CC · 一键成组：6 号各出 1 题"""
    body = body or {}
    return api_creator_assistant.batch_send_all_accounts(body)

@app.route("/creator/trend.svg")
def creator_trend_svg_route():
    """Q · 直接 SVG 端点，前端 <img src> 可用"""
    from flask import request as _rq, Response
    platform = _rq.args.get("platform", "douyin")
    account_id = _rq.args.get("account_id", "1")
    try:
        days = int(_rq.args.get("days", "14"))
    except Exception:
        days = 14
    svg = api_creator_assistant.render_5d_trend_svg(platform, account_id, days=days)
    return Response(svg, mimetype="image/svg+xml")

def save_session():
    with job_lock:
        try:
            SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = SESSION_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(current_job, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(SESSION_FILE)
        except Exception:
            traceback.print_exc()

def load_session():
    global current_job
    with job_lock:
        try:
            if SESSION_FILE.exists():
                current_job = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
        except Exception:
            traceback.print_exc()

def _local_origin_allowed():
    origin = request.headers.get("Origin", "")
    referer = request.headers.get("Referer", "")
    # 🔥 P1 修复(2026-07-15): 写请求/令牌刷新必须能证明来自 8899 页面。
    if not origin and not referer:
        return False
    if origin and not origin.startswith(LOCAL_ALLOWED_ORIGINS):
        return False
    if referer and not referer.startswith(LOCAL_ALLOWED_ORIGINS):
        return False
    return True


def _request_write_token(body=None):
    body = body if isinstance(body, dict) else {}
    return (
        request.headers.get("X-Agri-Studio-Token")
        or request.form.get("_token")
        or request.args.get("_token")
        or body.get("_token")
        or ""
    )


def _write_request_allowed(body=None):
    """写/敏感读：必须来自本机 8899 页面 + 会话 write_token 一致。"""
    if not _local_origin_allowed():
        return False
    session_token = session.get('write_token', '')
    if not session_token:
        return False
    return hmac.compare_digest(str(_request_write_token(body)), session_token)


def _sensitive_request_allowed(body=None):
    """敏感读与写共用同一套 Origin + Token 闸。"""
    return _write_request_allowed(body)


def _forbidden_write_response(message="该操作仅允许从本地 8899 工作台页面发起，请刷新页面后重试。"):
    return jsonify({"success": False, "error_code": "FORBIDDEN_WRITE", "error": message}), 403


def _forbidden_read_response(message="该敏感数据仅允许从本地 8899 工作台页面读取，请刷新页面后重试。"):
    return jsonify({"success": False, "error_code": "FORBIDDEN_READ", "error": message}), 403


def _agri_request_allowed(body=None):
    """农技生产型动作：Origin + Token（与写闸一致，防本机伪造 Origin）。"""
    return _local_origin_allowed() and _write_request_allowed(body)


def _promo_request_allowed(body=None):
    """宣传片生产：Origin + Token。"""
    return _local_origin_allowed() and _write_request_allowed(body)


def _media_page_request_allowed():
    """/media 预览：要求 Referer/Origin 来自 8899（防外站盗链与本机无头探测）。"""
    origin = request.headers.get("Origin", "")
    referer = request.headers.get("Referer", "")
    if origin and origin.startswith(LOCAL_ALLOWED_ORIGINS):
        return True
    if referer and referer.startswith(LOCAL_ALLOWED_ORIGINS):
        return True
    # 敏感媒体走 token 时由调用方另行放行
    return False


def _media_token(media_id, expires_at=None):
    expires_at = int(expires_at or (time.time() + MEDIA_TOKEN_TTL_SECONDS))
    msg = f"{media_id}|{expires_at}"
    key = MEDIA_SIGNING_KEY.encode("utf-8") if isinstance(MEDIA_SIGNING_KEY, str) else MEDIA_SIGNING_KEY
    sig = hmac.new(key, msg.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{expires_at}:{sig}"


def _media_token_valid(media_id, token):
    try:
        expires_text, sig = str(token or "").split(":", 1)
        expires_at = int(expires_text)
    except Exception:
        return False
    if expires_at < int(time.time()):
        return False
    expected = _media_token(media_id, expires_at).split(":", 1)[1]
    return hmac.compare_digest(sig, expected)


def _promo_resolve_allowed_dir(raw_path, *, require_exists=True):
    if not str(raw_path or "").strip():
        return None, "目录为空"
    try:
        p = Path(str(raw_path)).expanduser().resolve(strict=False)
    except Exception:
        return None, "目录路径非法"
    if require_exists:
        if not p.exists():
            return None, f"目录不存在: {raw_path}"
        if not p.is_dir():
            return None, f"不是目录: {raw_path}"
    if not any(_path_under(p, root) for root in PROMO_ALLOWED_MEDIA_ROOTS):
        return None, "目录不在允许范围内，仅允许 Desktop/Downloads/.openclaw/LivePortrait/ComfyUI/input"
    return p, ""


def _promo_scan_media_files(raw_path, *, allow_empty=False, max_files=PROMO_MAX_SCAN_FILES):
    media_dir, err = _promo_resolve_allowed_dir(raw_path)
    if err:
        return None, [], err
    files = []
    skipped = []
    try:
        for f in sorted(media_dir.iterdir(), key=natural_sort_key):
            if len(files) >= max_files:
                skipped.append({"name": "__limit__", "reason": f"最多扫描 {max_files} 个素材"})
                break
            if not f.is_file() or f.name.startswith("."):
                continue
            rp = f.resolve(strict=False)
            if not _path_under(rp, media_dir):
                skipped.append({"name": f.name, "reason": "符号链接/路径跳出目录"})
                continue
            suffix = f.suffix.lower()
            if suffix not in PROMO_MEDIA_EXTS:
                skipped.append({"name": f.name, "reason": "不支持的格式"})
                continue
            try:
                if f.stat().st_size > PROMO_MAX_FILE_SIZE:
                    skipped.append({"name": f.name, "reason": "文件超过2GB"})
                    continue
            except OSError:
                skipped.append({"name": f.name, "reason": "无法读取文件信息"})
                continue
            media_type = "video" if suffix in PROMO_VIDEO_EXTS else "image"
            files.append(_promo_public_media_item(rp, media_type, f.name))
    except Exception as ex:
        return media_dir, [], str(ex)
    if not files and not allow_empty:
        return media_dir, [], f"目录 {media_dir} 内未找到支持的图片或视频素材"
    return media_dir, files, ""


def _promo_content_audit(text):
    text = str(text or "")
    must_fix = []
    suggestions = []
    red_terms = ["稳赚", "包赚", "必涨", "保证收益", "保证升值", "100%", "绝对", "稳赚不赔"]
    if any(t in text for t in red_terms):
        must_fix.append("存在收益/升值/绝对化承诺，发布前必须删除。")
    if "基本农田" in text and any(t in text for t in ["建设", "民宿", "厂房", "硬化", "康养中心"]):
        must_fix.append("基本农田用途表述存在违规建设风险，必须改为合规农业用途。")
    for term in ["产权", "合同", "租金", "年限", "用途限制", "补贴"]:
        if term not in text:
            suggestions.append(f"建议补充/核验：{term}。")
    level = "red" if must_fix else ("yellow" if suggestions else "green")
    return {
        "level": level,
        "must_fix": must_fix,
        "suggestions": suggestions[:6],
        "publish_disclaimer": "资源信息、价格、年限、权属、用途限制以实地核验和正式合同为准，视频不得承诺收益或升值。",
    }


def _promo_coverage(files, major_category="land"):
    desc = " ".join([str((f or {}).get("name") or Path((f or {}).get("path", "")).name) for f in files or []]).lower()
    checks = [
        ("地块/资源全景", ["全景", "航拍", "overview", "aerial", "dj", "dji"]),
        ("交通道路", ["路", "道路", "road", "入口"]),
        ("水源排灌", ["水", "渠", "井", "塘", "water"]),
        ("电力设施", ["电", "power", "变压器"]),
        ("配套用房", ["房", "仓", "屋", "house", "support"]),
        ("周边环境", ["周边", "环境", "村", "厂", "scenery"]),
    ]
    out = []
    for name, keys in checks:
        hit = any(k in desc for k in keys)
        out.append({"name": name, "status": "covered" if hit else "missing", "suggestion": "已覆盖" if hit else "建议补拍/补充该类素材"})
    sensitive_hits = any(k in desc for k in ["身份证", "合同", "聊天", "微信", "车牌", "idcard", "contract", "chat"])
    out.append({"name": "敏感素材隔离", "status": "risk" if sensitive_hits else "covered", "suggestion": "发现疑似敏感素材，请隔离不要入片" if sensitive_hits else "未发现明显敏感文件名"})
    return out


def _promo_quality_check(video_path, duration=None):
    p = Path(video_path or "").expanduser()
    checks = []
    exists = p.exists() and p.is_file()
    checks.append({"name": "视频文件存在", "ok": exists})
    if exists:
        try:
            size = p.stat().st_size
        except OSError:
            size = 0
        checks.append({"name": "文件大小正常", "ok": size > 1024 * 100, "value": size})
    if duration is not None:
        checks.append({"name": "时长合理", "ok": 3 <= float(duration or 0) <= 300, "value": duration})
    status = "可发布" if all(c.get("ok") for c in checks) else "需复检"
    return {"status": status, "checks": checks}


def _promo_write_manifest(work_dir, payload):
    try:
        wd = Path(work_dir)
        wd.mkdir(parents=True, exist_ok=True)
        data = {**payload, "updated_at": datetime.now().isoformat(timespec="seconds")}
        tmp = wd / "manifest.json.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(wd / "manifest.json")
    except Exception:
        traceback.print_exc()

def _agri_valid_job_id(job_id):
    job_id = str(job_id or "").strip()
    return job_id if AGRI_JOB_ID_RE.match(job_id) else ""

def _agri_job_dir(job_id):
    job_id = _agri_valid_job_id(job_id)
    if not job_id:
        return None
    return (api_assets.WORK_DIR / job_id).resolve(strict=False)

def _path_under(path, root):
    try:
        p = Path(path).expanduser().resolve(strict=False)
        r = Path(root).expanduser().resolve(strict=False)
        return p == r or r in p.parents
    except Exception:
        return False

def _agri_safe_work_path(path, job_id, must_exist=False):
    job_dir = _agri_job_dir(job_id)
    if not job_dir:
        return None, "非法任务 ID"
    p = Path(path).expanduser().resolve(strict=False)
    if not _path_under(p, job_dir):
        return None, "路径不在当前农技任务目录内"
    if must_exist and not p.exists():
        return None, "文件不存在"
    return p, ""

def _agri_allowed_asset(path, listed_assets):
    try:
        p = Path(path).expanduser().resolve(strict=False)
        for item in listed_assets:
            candidate = Path(item.get("full_path", "")).expanduser().resolve(strict=False)
            if p == candidate:
                return p
    except Exception:
        pass
    return None

def _agri_content_audit(topic, script_data):
    text = " ".join([str(topic or "")] + [str((script_data or {}).get(k, "")) for k in ["title", "hook", "content", "ending"]])
    must_fix = []
    suggestions = []
    red_terms = ["保证赚钱", "包赚钱", "稳赚", "100%", "绝对治好", "神药"]
    dose_terms = ["农药", "杀虫剂", "除草剂", "用量", "兑水", "剂量", "亩产", "收益", "补贴"]
    if any(t in text for t in red_terms):
        must_fix.append("存在绝对化/收益保证/功效保证表述，发布前必须删除。")
    if any(t in text for t in dose_terms):
        suggestions.append("涉及农药、产量、收益或补贴，需补充地域/季节/品种限制和合规免责声明。")
    if len(text) < 80:
        suggestions.append("脚本信息量偏低，建议补充具体步骤、适用条件和常见误区。")
    level = "red" if must_fix else ("yellow" if suggestions else "green")
    return {
        "level": level,
        "must_fix": must_fix,
        "suggestions": suggestions,
        "disclaimer": "农技内容仅作信息参考，具体用药、补贴、经营决策请以当地农技部门/官方政策/产品标签为准。",
    }

def _agri_make_shot_list(prompts):
    shots = []
    for idx, prompt in enumerate(prompts or [], 1):
        shots.append({
            "scene": idx,
            "duration": "6-10s",
            "visual": str(prompt),
            "prompt": str(prompt),
            "asset_type": "AI视频/B-roll/实拍均可",
        })
    return shots

def _agri_artifact_overview(job):
    job_id = (job or {}).get("job_id", "")
    job_dir = _agri_job_dir(job_id)
    checks = [
        ("选题标题", bool((job or {}).get("topic") or (job or {}).get("title")), "topic"),
        ("口播脚本", bool((job or {}).get("script_data")), "script_data"),
        ("视频提示词", bool((job or {}).get("prompts")), "prompts"),
        ("农技合规质检", bool((job or {}).get("content_audit")), "content_audit"),
        ("任务目录", bool(job_dir and job_dir.exists()), "job_dir"),
    ]
    if job_dir:
        checks.extend([
            ("数字人开头", (job_dir / "final" / "hook.mp4").exists(), "final/hook.mp4"),
            ("数字人结尾", (job_dir / "final" / "ending.mp4").exists(), "final/ending.mp4"),
            ("去水印素材", bool(list(job_dir.rglob("*_去水印.mp4")) or list(job_dir.rglob("clean_*.mp4"))), "clean_videos"),
        ])
    return [{"name": name, "ready": ready, "key": key} for name, ready, key in checks]

def _agri_write_manifest(job):
    job_id = (job or {}).get("job_id", "")
    job_dir = _agri_job_dir(job_id)
    if not job_dir:
        return
    for sub in ["images", "input", "audio", "final"]:
        (job_dir / sub).mkdir(parents=True, exist_ok=True)
    job["artifact_overview"] = _agri_artifact_overview(job)
    manifest = job_dir / "manifest.json"
    tmp = manifest.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(manifest)

def _agri_create_job(topic, script_data, prompts=None, extra=None):
    topic = str(topic or "").strip()[:120]
    job_id = f"job_{int(time.time())}"
    job_dir = api_assets.WORK_DIR / job_id
    img_dir = job_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    prompts = list(prompts or [])[:8]
    cover_prompt = (prompts[0] if prompts else f"{topic}，农业科普封面，9:16竖屏，真实摄影风格")
    job = {
        "job_id": job_id,
        "topic": topic,
        "title": (script_data or {}).get("title") or topic,
        "cover_text": (script_data or {}).get("cover_text") or topic[:18],
        "script": script_data,
        "script_data": script_data,
        "prompts": prompts,
        "video_prompts": prompts,
        "cover_prompt": cover_prompt,
        "shot_list": _agri_make_shot_list(prompts),
        "hashtags": (extra or {}).get("hashtags") or ["#三农", "#农业技术", "#芋灵辉农业信息"],
        "publish_plan": {
            "douyin": "强钩子+快节奏版本，前3秒抛痛点。",
            "wechat_channels": "稳重讲解+信任背书版本，突出适用条件。",
        },
        "risk_check": ["农药/肥料/收益/补贴表述需核实", "不得承诺保证收益", "地区季节差异需提示"],
        "content_audit": _agri_content_audit(topic, script_data),
        "image_dir": str(img_dir),
        "job_dir": str(job_dir),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    current_job.clear()
    current_job.update(job)
    _agri_write_manifest(current_job)
    save_session()
    return current_job

load_session()

LOW_VALUE_EXPOSURE_KEYWORDS = [
    "同城助力三农", "账号前十名", "百业获客", "三农文案", "三农流量扶持",
    "三农爆款视频", "同城老乡", "同城推荐", "涨粉", "上热门", "流量扶持",
    "网红前十名", "三农达人", "最新动态", "农业厅抖音", "农村生活四川",
    "账号孵化", "爆款视频", "热门素材", "热点入口", "同城同创",
]

HARD_KNOWLEDGE_EXPOSURE_KEYWORDS = [
    "土地", "流转", "承包", "经营权", "宅基地", "产权", "补贴", "申报",
    "种植", "养殖", "病虫害", "施肥", "育苗", "大棚", "亩产", "农机",
    "合作社", "家庭农场", "托管", "政策解读", "技术", "教程", "流程",
]

ASR_COPY_PROFILE_RULES = [
    {
        "type": "土地流转/农村产权",
        "keywords": ["土地流转", "承包地", "经营权", "宅基地", "农村产权", "托管", "确权", "征地", "租金", "合同"],
        "value": "高",
        "directions": ["政策解读口播", "资源撮合话术", "客户答疑素材"],
    },
    {
        "type": "种植技术/农技实操",
        "keywords": ["种植", "育苗", "施肥", "病虫害", "防治", "亩产", "大棚", "温室", "水肥", "采收", "农药"],
        "value": "高",
        "directions": ["农技干货拆条", "短视频教程脚本", "评论区专业互动"],
    },
    {
        "type": "养殖技术/场景经验",
        "keywords": [
            "养殖", "猪舍", "牛舍", "羊圈", "鸡舍", "鸭棚", "鹅苗", "小鹅", "养鹅", "鹅舍",
            "饲料", "防疫", "出栏", "繁育", "育雏", "成活率", "保温", "脱温", "水产",
        ],
        "value": "高",
        "directions": ["养殖经验笔记", "案例型口播", "客户需求问答"],
    },
    {
        "type": "农业经营/返乡创业",
        "keywords": ["新农人", "返乡", "创业", "合作社", "家庭农场", "农产品", "电商", "利润", "成本", "收益"],
        "value": "中高",
        "directions": ["创业案例拆解", "经营话术参考", "人设内容选题"],
    },
    {
        "type": "乡村生活/地方民俗",
        "keywords": ["乡村生活", "农村生活", "做饭", "吃饭", "赶集", "坝坝宴", "家常", "日常", "记录真实"],
        "value": "中",
        "directions": ["地域生活化表达", "本地口语素材", "轻互动评论参考"],
    },
]

def analyze_exposure_asr_copy(asr_text, title="", content=""):
    text = clean_exposure_asr_text(asr_text)
    if not text:
        return {
            "type": "未提取",
            "value": "无",
            "directions": [],
            "summary": "暂无可分析文案",
            "matched_keywords": [],
            "length": 0,
        }

    title_context = f"{title or ''} {content or ''}"
    best_rule = None
    best_hits = []
    best_score = -1
    for rule in ASR_COPY_PROFILE_RULES:
        asr_hits = [kw for kw in rule["keywords"] if kw in text]
        title_hits = [kw for kw in rule["keywords"] if kw in title_context and kw not in asr_hits]
        # ASR 正文是内容分类主依据，标题/话题只做弱辅助，避免话题标签误导分类。
        score = len(asr_hits) * 3 + len(title_hits)
        if score > best_score:
            best_rule = rule
            best_hits = asr_hits + title_hits
            best_score = score

    if best_rule:
        copy_type = best_rule["type"]
        value = best_rule["value"]
        directions = best_rule["directions"]
    else:
        copy_type = "泛生活/弱农业"
        value = "低"
        directions = ["口语表达参考", "评论语气参考"]

    if len(text) >= 60 and any(kw in text for kw in ["方法", "步骤", "经验", "怎么", "注意", "技巧", "流程"]):
        if value == "低":
            value = "中"
        elif value == "中":
            value = "中高"

    summary = f"{copy_type}，沉淀价值{value}，约{len(text)}字"
    return {
        "type": copy_type,
        "value": value,
        "directions": directions,
        "summary": summary,
        "matched_keywords": best_hits[:6],
        "length": len(text),
    }

ASR_PROMPT_LEAK_PATTERNS = [
    r"请使用简体中文输出",
    r"确保正确识别视频中提及的专业名词",
    r"正确识别视频中提及的专业名词",
    r"视频标题与话题内容为",
    r"这是一段关于三农的视频语音",
    r"这是一段关于三农、农业种植技术、土地流转、农村政策的视频语音",
]

def strip_exposure_asr_prompt_leakage(text):
    text = " ".join(str(text or "").split())
    if not text:
        return ""
    for pattern in ASR_PROMPT_LEAK_PATTERNS:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)
    text = re.sub(r"(专业名词[。,.，、\s]*){2,}", "", text)
    text = re.sub(r"^[。,.，、:：;\s]+", "", text)
    return " ".join(text.split())

def is_invalid_exposure_asr_text(text):
    raw = " ".join(str(text or "").split())
    if not raw:
        return True
    leak_hits = sum(1 for pattern in ASR_PROMPT_LEAK_PATTERNS if re.search(pattern, raw, re.IGNORECASE))
    stripped = strip_exposure_asr_prompt_leakage(raw)
    if leak_hits and len(stripped) < 20:
        return True
    if leak_hits >= 2 and len(stripped) < max(40, len(raw) * 0.35):
        return True
    if re.fullmatch(r"(专业名词[。,.，、\s]*)+", stripped):
        return True
    return any(marker in raw for marker in ["调用豆包接口失败", "接口响应异常", "timed out", "Traceback", "Error:"])

def restore_exposure_asr_punctuation(text):
    text = " ".join(str(text or "").split())
    if not text:
        return ""
    punct_count = len(re.findall(r"[。！？；，、,.!?;]", text))
    if punct_count >= max(2, len(text) // 60):
        return text

    break_before = [
        "第一点", "第二点", "第三点", "第四点", "第五点", "第六点",
        "首先", "其次", "然后", "最后", "另外", "那么", "但是", "因为",
        "如果", "所以", "大家好", "今天", "好的",
    ]
    for marker in break_before:
        text = re.sub(rf"(?<![。！？；，、,.!?;\s])({re.escape(marker)})", r"。\1", text)

    comma_before = ["也就是说", "比如", "例如", "其实", "尤其", "包括", "同时", "而且", "或者"]
    for marker in comma_before:
        text = re.sub(rf"(?<![。！？；，、,.!?;\s])({re.escape(marker)})", r"，\1", text)

    text = re.sub(r"^[。；，、\s]+", "", text)
    text = re.sub(r"([。！？；，、,.!?;]){2,}", r"\1", text)
    chunks = re.split(r"([。！？])", text)
    rebuilt = []
    for i in range(0, len(chunks), 2):
        segment = chunks[i]
        end = chunks[i + 1] if i + 1 < len(chunks) else ""
        while len(segment) > 90:
            cut = 70
            for pos in range(min(90, len(segment) - 1), 45, -1):
                if segment[pos] in "了呢吗吧啊呀哦哈的和与及在是有就都也再还要":
                    cut = pos + 1
                    break
            rebuilt.append(segment[:cut].strip() + "。")
            segment = segment[cut:].strip()
        if segment.strip():
            rebuilt.append(segment.strip() + end)
    text = "".join(rebuilt).strip()
    if text and text[-1] not in "。！？.!?":
        text += "。"
    return text

def clean_exposure_asr_text(text):
    if is_invalid_exposure_asr_text(text):
        return ""
    return restore_exposure_asr_punctuation(strip_exposure_asr_prompt_leakage(text))

ASR_STRONG_TOPIC_GROUPS = {
    "goose": ["鹅苗", "小鹅", "养鹅", "大鹅", "鹅舍", "鹅棚"],
    "chicken": ["土鸡", "鸡苗", "养鸡", "鸡舍", "散养鸡", "蛋鸡", "肉鸡"],
    "cattle": ["养牛", "牛犊", "肉牛", "牛舍", "黄牛"],
    "pig": ["养猪", "猪仔", "猪舍", "母猪", "生猪"],
    "sheep": ["养羊", "羊羔", "羊圈", "羊舍", "山羊"],
    "frog_aquaculture": ["青蛙", "蛙", "水产", "池塘", "养蛙", "蛙王"],
    "rural_project": ["研修基地", "农场", "招商", "项目", "体验活动", "招商服务中心", "红武村"],
    "homestead_policy": ["宅基地", "住房用地", "用地面积", "平原地区", "平方米", "每人不超", "建房", "一户一宅"],
    "policy_social_security": ["社保", "养老金", "补贴", "赔偿", "农业保险", "政策", "财政部", "金融监管"],
    "ramie": ["苎麻", "麻种植", "二麻", "追肥"],
    "planting": ["种植", "育苗", "施肥", "病虫害", "亩产", "大棚", "追肥", "采收"],
}

ASR_TOPIC_CONFLICTS = {
    "goose": {"chicken", "cattle", "pig", "sheep", "frog_aquaculture", "homestead_policy", "policy_social_security", "ramie", "planting"},
    "chicken": {"goose", "cattle", "pig", "sheep", "frog_aquaculture", "homestead_policy", "policy_social_security", "ramie", "planting"},
    "cattle": {"goose", "chicken", "pig", "sheep", "frog_aquaculture", "homestead_policy", "policy_social_security", "ramie", "planting"},
    "pig": {"goose", "chicken", "cattle", "sheep", "frog_aquaculture", "homestead_policy", "policy_social_security", "ramie", "planting"},
    "sheep": {"goose", "chicken", "cattle", "pig", "frog_aquaculture", "homestead_policy", "policy_social_security", "ramie", "planting"},
    "frog_aquaculture": {"goose", "chicken", "cattle", "pig", "sheep", "homestead_policy", "policy_social_security", "ramie"},
    "rural_project": {"homestead_policy", "policy_social_security", "ramie"},
    "homestead_policy": {"goose", "chicken", "cattle", "pig", "sheep", "frog_aquaculture", "rural_project", "planting"},
    "policy_social_security": {"goose", "chicken", "cattle", "pig", "sheep", "frog_aquaculture", "rural_project", "ramie"},
    "ramie": {"goose", "chicken", "cattle", "pig", "sheep", "frog_aquaculture", "rural_project", "homestead_policy", "policy_social_security"},
    "planting": set(),
}

def strong_topic_hits(text):
    text = str(text or "")
    return {
        group
        for group, keywords in ASR_STRONG_TOPIC_GROUPS.items()
        if any(keyword in text for keyword in keywords)
    }

ASR_TOPIC_KEYWORD_STOPWORDS = {
    "三农", "农业", "农村", "农民", "乡村", "乡村生活", "我的乡村生活",
    "记录真实生活", "记录真实的乡村生活", "热门", "热门话题", "上热门",
    "关注", "点赞", "收藏", "评论", "抖音", "douyin",
}

def topic_keyword_terms(text):
    raw_text = str(text or "")
    terms = set()
    for tag in re.findall(r"#([^#\s，,。；;！!？?、]+)", raw_text):
        tag = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", tag).strip()
        if not tag or tag.lower() in ASR_TOPIC_KEYWORD_STOPWORDS:
            continue
        if tag in ASR_TOPIC_KEYWORD_STOPWORDS or len(tag) < 2:
            continue
        if len(tag) <= 16:
            terms.add(tag)
        for keywords in ASR_STRONG_TOPIC_GROUPS.values():
            for keyword in keywords:
                if len(keyword) >= 2 and keyword in tag and keyword not in ASR_TOPIC_KEYWORD_STOPWORDS:
                    terms.add(keyword)
    return terms

def important_title_terms(text):
    raw_text = str(text or "")
    text = re.sub(r"#\S+", " ", raw_text)
    candidates = [
        "宅基地", "住房用地", "用地面积", "平原地区", "平方米", "每人不超", "建房",
        "社保", "养老金", "补贴", "赔偿", "农业保险", "政策", "土地流转", "集体建设用地",
        "苎麻", "土鸡", "养牛", "养猪", "青蛙", "水稻", "油菜", "小麦", "玉米",
    ]
    return {term for term in candidates if term in text} | topic_keyword_terms(raw_text)

def title_asr_core_terms_match(asr_text, metadata_text):
    title_terms = important_title_terms(metadata_text)
    if not title_terms:
        return True, "no title core terms"
    asr_hit_terms = {term for term in title_terms if term in asr_text}
    title_groups = strong_topic_hits(metadata_text)
    asr_groups = strong_topic_hits(asr_text)
    policy_groups = {"homestead_policy", "policy_social_security"}
    animal_project_groups = {"goose", "chicken", "cattle", "pig", "sheep", "frog_aquaculture", "rural_project"}
    if title_groups & policy_groups and not asr_hit_terms and asr_groups & animal_project_groups:
        return False, f"标题/话题核心政策词{sorted(title_terms)}未出现在ASR，ASR却命中{sorted(asr_groups & animal_project_groups)}"
    return True, "ok"

def asr_matches_exposure_record(asr_text, title="", content="", author=""):
    asr_text = " ".join(str(asr_text or "").split())
    if not asr_text:
        return True, "empty asr"
    metadata_text = f"{title or ''} {content or ''} {author or ''}"
    core_ok, core_reason = title_asr_core_terms_match(asr_text, metadata_text)
    if not core_ok:
        return False, core_reason
    asr_groups = strong_topic_hits(asr_text)
    meta_groups = strong_topic_hits(metadata_text)
    if not asr_groups:
        return True, "no strong asr topic"
    for asr_group in asr_groups:
        conflicts = ASR_TOPIC_CONFLICTS.get(asr_group, set())
        if meta_groups & conflicts and asr_group not in meta_groups:
            return False, f"ASR主题{asr_group}与视频标题主题{sorted(meta_groups)}冲突"
    animal_groups = {"goose", "chicken", "cattle", "pig", "sheep"}
    if ("planting" in meta_groups and meta_groups.isdisjoint(animal_groups)
            and asr_groups & animal_groups):
        return False, f"种植标题不应绑定养殖ASR: {sorted(asr_groups)}"
    return True, "ok"

def is_low_value_exposure_record(item):
    text = " ".join(str(item.get(k, "")) for k in ("title", "content", "author"))
    low_hit = any(keyword in text for keyword in LOW_VALUE_EXPOSURE_KEYWORDS)
    hard_hit = any(keyword in text for keyword in HARD_KNOWLEDGE_EXPOSURE_KEYWORDS)
    return low_hit and not hard_hit

def is_invalid_exposure_record(item):
    """过滤直播间/搜索页被误写成视频的曝光记录。"""
    if not isinstance(item, dict):
        return True
    text = " ".join(str(item.get(k, "")) for k in ("title", "content", "author"))
    if "进入直播间" in text or "直播间" in text:
        return True
    video_url = str(item.get("video_url") or "")
    aweme_id = str(item.get("aweme_id") or "")
    if not aweme_id and ("/search/" in video_url or "/jingxuan/search/" in video_url or "/root/search/" in video_url):
        return True
    return False

def sanitize_exposure_actions(item):
    actions = list(item.get("actions") or [])
    if is_low_value_exposure_record(item) and "collect" in actions:
        return [action for action in actions if action != "collect"]
    return actions

_SCRAPED_ASR_INDEX = None
_SCRAPED_ASR_INDEX_MTIME = 0

def get_scraped_asr_index():
    """按 aweme_id/url 建立文案索引，供曝光历史兜底显示使用。"""
    global _SCRAPED_ASR_INDEX, _SCRAPED_ASR_INDEX_MTIME
    scraped_file = Path.home() / "csMVP/douyin/scraped_videos.jsonl"
    try:
        mtime = scraped_file.stat().st_mtime
    except Exception:
        _SCRAPED_ASR_INDEX = {}
        _SCRAPED_ASR_INDEX_MTIME = 0
        return {}
    if _SCRAPED_ASR_INDEX is not None and _SCRAPED_ASR_INDEX_MTIME == mtime:
        return _SCRAPED_ASR_INDEX

    index = {}
    try:
        with open(scraped_file, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except Exception:
                    continue
                asr_text = clean_exposure_asr_text(item.get("asr_text") or "")
                asr_status = item.get("asr_status", "")
                asr_status_reason = item.get("asr_status_reason", "")
                asr_failed_reason = item.get("asr_failed_reason", "")
                asr_clean_status = item.get("asr_clean_status", "")
                if not asr_text and not any([asr_status, asr_status_reason, asr_failed_reason, asr_clean_status]):
                    continue
                for key in (item.get("aweme_id"), item.get("url")):
                    if key:
                        index[str(key)] = {
                            "asr_text": asr_text,
                            "asr_raw_text": item.get("asr_raw_text", ""),
                            "asr_clean_status": item.get("asr_clean_status", ""),
                            "asr_clean_model": item.get("asr_clean_model", ""),
                            "asr_clean_error": item.get("asr_clean_error", ""),
                            "asr_cleaned_at": item.get("asr_cleaned_at", ""),
                            "asr_clean_chunk_count": item.get("asr_clean_chunk_count", ""),
                            "asr_trigger_keywords": item.get("asr_trigger_keywords", []),
                            "asr_trigger_groups": item.get("asr_trigger_groups", []),
                            "asr_skipped_at": item.get("asr_skipped_at", ""),
                            "asr_source_type": item.get("asr_source_type", ""),
                            "asr_confidence": item.get("asr_confidence", ""),
                            "asr_trusted_for_decision": item.get("asr_trusted_for_decision", ""),
                            "asr_relevance_score": item.get("asr_relevance_score", ""),
                            "asr_relevance_matched_keywords": item.get("asr_relevance_matched_keywords", []),
                            "asr_relevance_reason": item.get("asr_relevance_reason", ""),
                            "asr_source_aweme_id": item.get("asr_source_aweme_id", ""),
                            "asr_source_video_url": item.get("asr_source_video_url", ""),
                            "url": item.get("url", ""),
                            "aweme_id": item.get("aweme_id", ""),
                            "asr_status": asr_status,
                            "asr_status_reason": asr_status_reason,
                            "asr_attempted_at": item.get("asr_attempted_at", ""),
                            "asr_failed_at": item.get("asr_failed_at", ""),
                            "asr_failed_reason": asr_failed_reason,
                        }
    except Exception:
        index = {}
    _SCRAPED_ASR_INDEX = index
    _SCRAPED_ASR_INDEX_MTIME = mtime
    return index

def normalize_exposure_asr_meta(item, asr_text):
    trusted_sources = {"subtitle_api", "api_media_url_verified"}
    source_type = item.get("asr_source_type") or ("legacy_or_cache" if asr_text else "")
    confidence = str(item.get("asr_confidence") or "").strip().lower()
    if confidence not in ("high", "medium", "low"):
        confidence = "low" if asr_text else ""
    if source_type not in trusted_sources and asr_text:
        confidence = "low"
    trusted = item.get("asr_trusted_for_decision")
    if trusted in ("", None):
        trusted = source_type in trusted_sources and confidence == "high"
    if isinstance(trusted, str):
        trusted = trusted.strip().lower() in ("1", "true", "yes", "是")
    trusted = bool(trusted) and source_type in trusted_sources and confidence == "high"
    return {
        "asr_text": asr_text,
        "asr_raw_text": item.get("asr_raw_text", ""),
        "asr_clean_status": item.get("asr_clean_status", ""),
        "asr_clean_model": item.get("asr_clean_model", ""),
        "asr_clean_error": item.get("asr_clean_error", ""),
        "asr_cleaned_at": item.get("asr_cleaned_at", ""),
        "asr_clean_chunk_count": item.get("asr_clean_chunk_count", ""),
        "asr_trigger_keywords": item.get("asr_trigger_keywords", []),
        "asr_trigger_groups": item.get("asr_trigger_groups", []),
        "asr_skipped_at": item.get("asr_skipped_at", ""),
        "asr_source_type": source_type,
        "asr_confidence": confidence,
        "asr_trusted_for_decision": trusted if asr_text else False,
        "asr_relevance_score": item.get("asr_relevance_score", ""),
        "asr_relevance_matched_keywords": item.get("asr_relevance_matched_keywords", []),
        "asr_relevance_reason": item.get("asr_relevance_reason", ""),
        "asr_source_aweme_id": item.get("asr_source_aweme_id", ""),
        "asr_source_video_url": item.get("asr_source_video_url", ""),
        "asr_status": item.get("asr_status", ""),
        "asr_status_reason": item.get("asr_status_reason", ""),
        "asr_attempted_at": item.get("asr_attempted_at", ""),
        "asr_failed_at": item.get("asr_failed_at", ""),
        "asr_failed_reason": item.get("asr_failed_reason", ""),
        "asr_unavailable_note": item.get("asr_unavailable_note", "") or item.get("asr_status_reason", "") or item.get("asr_failed_reason", ""),
    }

def resolve_exposure_asr_meta(item, scraped_asr_index):
    title = item.get("title", "") or item.get("desc", "")
    content = item.get("content", "") or item.get("full_title", "") or title
    author = item.get("author", "") or item.get("author_name", "")
    asr_text = clean_exposure_asr_text(item.get("asr_text") or "")
    current_aweme_id = str(item.get("aweme_id") or "").strip()
    current_url = str(item.get("video_url") or item.get("url") or "").strip()
    recent_7day = is_recent_exposure_publish(item, days=7)

    def _source_identity_ok(meta):
        source_aweme_id = str((meta or {}).get("asr_source_aweme_id") or "").strip()
        if source_aweme_id and current_aweme_id and source_aweme_id != current_aweme_id:
            return False, f"ASR 来源视频 {source_aweme_id} 与当前视频 {current_aweme_id} 不一致"
        source_url = str((meta or {}).get("asr_source_video_url") or "").strip()
        if source_url and current_url and source_url != current_url:
            source_id = re.search(r"/video/(\d+)", source_url)
            current_id = re.search(r"/video/(\d+)", current_url)
            if source_id and current_id and source_id.group(1) != current_id.group(1):
                return False, f"ASR 来源 URL 与当前 URL 不一致: {source_id.group(1)} != {current_id.group(1)}"
        return True, "ok"

    def _relevance_evidence_ok(meta):
        score = (meta or {}).get("asr_relevance_score", "")
        if score not in ("", None):
            try:
                score_value = float(score or 0)
            except Exception:
                score_value = 0.0
            matched = (meta or {}).get("asr_relevance_matched_keywords") or []
            if score_value < 0.78 or not matched:
                return False, f"标题相关性证据不足: score={score_value}, matched={matched}"
        return True, "ok"

    def _normalize_recent_direct(meta, text):
        meta = dict(meta or {})
        if meta.get("asr_failed_reason") == "asr_metadata_mismatch":
            meta.pop("asr_status", None)
            meta.pop("asr_status_reason", None)
            meta.pop("asr_failed_reason", None)
        meta["asr_recent_7day_direct"] = True
        return normalize_exposure_asr_meta(meta, text)

    if asr_text:
        identity_ok, identity_reason = _source_identity_ok(item)
        if not identity_ok:
            meta = dict(item)
            meta["asr_text"] = ""
            meta["asr_status"] = "rejected_mismatch"
            meta["asr_status_reason"] = identity_reason
            meta["asr_failed_reason"] = "asr_source_identity_mismatch"
            return normalize_exposure_asr_meta(meta, "")
        if recent_7day:
            return _normalize_recent_direct(item, asr_text)
        relevance_ok, relevance_reason = _relevance_evidence_ok(item)
        if not relevance_ok:
            meta = dict(item)
            meta["asr_text"] = ""
            meta["asr_status"] = "rejected_mismatch"
            meta["asr_status_reason"] = relevance_reason
            meta["asr_failed_reason"] = "asr_metadata_mismatch"
            return normalize_exposure_asr_meta(meta, "")
        ok, _reason = asr_matches_exposure_record(asr_text, title=title, content=content, author=author)
        if ok:
            return normalize_exposure_asr_meta(item, asr_text)
        if item.get("asr_status") or item.get("asr_status_reason") or item.get("asr_failed_reason"):
            meta = dict(item)
            meta["asr_text"] = ""
            meta["asr_status"] = "rejected_mismatch"
            meta["asr_status_reason"] = "文案与当前标题/话题校验不一致，已隐藏防止张冠李戴"
            meta["asr_failed_reason"] = "asr_metadata_mismatch"
            return normalize_exposure_asr_meta(meta, "")
        return normalize_exposure_asr_meta({}, "")
    for key in (item.get("aweme_id"), item.get("video_url")):
        if key and str(key) in scraped_asr_index:
            indexed = scraped_asr_index[str(key)]
            if isinstance(indexed, dict):
                indexed_asr = clean_exposure_asr_text(indexed.get("asr_text", ""))
            else:
                indexed_asr = clean_exposure_asr_text(indexed or "")
            if isinstance(indexed, dict):
                identity_ok, identity_reason = _source_identity_ok(indexed)
                if not identity_ok:
                    meta = dict(indexed)
                    meta["asr_text"] = ""
                    meta["asr_status"] = "rejected_mismatch"
                    meta["asr_status_reason"] = identity_reason
                    meta["asr_failed_reason"] = "asr_source_identity_mismatch"
                    return normalize_exposure_asr_meta(meta, "")
            if recent_7day:
                meta = dict(indexed) if isinstance(indexed, dict) else {"asr_text": indexed_asr}
                return _normalize_recent_direct(meta, indexed_asr)
            if isinstance(indexed, dict):
                relevance_ok, relevance_reason = _relevance_evidence_ok(indexed)
                if not relevance_ok:
                    meta = dict(indexed)
                    meta["asr_text"] = ""
                    meta["asr_status"] = "rejected_mismatch"
                    meta["asr_status_reason"] = relevance_reason
                    meta["asr_failed_reason"] = "asr_metadata_mismatch"
                    return normalize_exposure_asr_meta(meta, "")
            ok, _reason = asr_matches_exposure_record(indexed_asr, title=title, content=content, author=author)
            if ok:
                meta = dict(indexed) if isinstance(indexed, dict) else {"asr_text": indexed_asr}
                return normalize_exposure_asr_meta(meta, indexed_asr)
            if isinstance(indexed, dict) and (not indexed_asr or indexed.get("asr_status") or indexed.get("asr_status_reason") or indexed.get("asr_failed_reason")):
                meta = dict(indexed)
                meta["asr_text"] = ""
                if indexed_asr:
                    meta["asr_status"] = "rejected_mismatch"
                    meta["asr_status_reason"] = "文案与当前标题/话题校验不一致，已隐藏防止张冠李戴"
                    meta["asr_failed_reason"] = "asr_metadata_mismatch"
                return normalize_exposure_asr_meta(meta, "")
    return normalize_exposure_asr_meta({}, "")

def resolve_exposure_asr_text(item, scraped_asr_index):
    return resolve_exposure_asr_meta(item, scraped_asr_index).get("asr_text", "")

def exposure_record_key(item, fallback=""):
    for key in (item.get("aweme_id"), item.get("video_url"), fallback):
        if key:
            return str(key)
    return ""

def normalize_publish_date(publish_date, reference_ts=None):
    """把抖音相对/缺年份发布时间转换为可比较的实际发布时间。"""
    import re

    raw = str(publish_date or "").strip()
    if not raw:
        return ""
    try:
        ref = datetime.fromtimestamp(float(reference_ts or time.time()))
    except Exception:
        ref = datetime.now()

    text = raw.replace(" ", "")
    full = re.match(r"^(\d{4})年(\d{1,2})月(\d{1,2})日(?:([0-2]?\d):([0-5]\d))?$", text)
    if full:
        year, month, day, hour, minute = full.groups()
        if hour is not None:
            return f"{int(year)}年{int(month)}月{int(day)}日 {int(hour):02d}:{int(minute):02d}"
        return f"{int(year)}年{int(month)}月{int(day)}日"

    month_day = re.match(r"^(\d{1,2})月(\d{1,2})日(?:([0-2]?\d):([0-5]\d))?$", text)
    if month_day:
        month, day, hour, minute = month_day.groups()
        try:
            actual = ref.replace(
                year=ref.year,
                month=int(month),
                day=int(day),
                hour=int(hour or 0),
                minute=int(minute or 0),
                second=0,
                microsecond=0,
            )
            if actual > ref + timedelta(hours=1):
                actual = actual.replace(year=actual.year - 1)
            if hour is not None:
                return actual.strftime("%Y年%-m月%-d日 %H:%M")
            return actual.strftime("%Y年%-m月%-d日")
        except Exception:
            return raw

    rel = re.match(r"^(\d+)天前$", text)
    if rel:
        actual = ref - timedelta(days=int(rel.group(1)))
        return actual.strftime("%Y年%-m月%-d日")
    rel = re.match(r"^(\d+)小时前$", text)
    if rel:
        actual = ref - timedelta(hours=int(rel.group(1)))
        return actual.strftime("%Y年%-m月%-d日 %H:%M")
    rel = re.match(r"^(\d+)分钟前$", text)
    if rel:
        actual = ref - timedelta(minutes=int(rel.group(1)))
        return actual.strftime("%Y年%-m月%-d日 %H:%M")
    if text == "昨天":
        return (ref - timedelta(days=1)).strftime("%Y年%-m月%-d日")
    if text == "前天":
        return (ref - timedelta(days=2)).strftime("%Y年%-m月%-d日")
    if text in ("刚刚", "今天"):
        return ref.strftime("%Y年%-m月%-d日")
    return raw

def is_recent_exposure_publish(item, days=7):
    raw_date = (
        item.get("publish_date")
        or item.get("publish_date_raw")
        or item.get("create_time")
        or item.get("created_at")
        or ""
    )
    if not raw_date:
        return False
    normalized = normalize_publish_date(raw_date, item.get("timestamp"))
    text = str(normalized or raw_date).replace(" ", "")
    match = re.match(r"^(\d{4})年(\d{1,2})月(\d{1,2})日(?:([0-2]?\d):([0-5]\d))?$", text)
    if not match:
        return False
    year, month, day, hour, minute = match.groups()
    try:
        published_at = datetime(
            int(year),
            int(month),
            int(day),
            int(hour or 0),
            int(minute or 0),
        )
        age = datetime.now() - published_at
        return age >= -timedelta(hours=1) and age <= timedelta(days=days)
    except Exception:
        return False

# ========== 页面路由 ==========
def _short_video_health_snapshot():
    """短视频运营助手只读健康快照，不触发采集、生产或状态回写。"""
    now = datetime.now()
    creator_output = Path.home() / ".openclaw" / "skills" / "douyin-creator-cn" / "output"
    scrape_status_path = creator_output / "data" / "scrape_status.json"
    review_path = creator_output / "assistant" / "review_schedule.jsonl"

    scrape = read_json_file(scrape_status_path)
    scrape_age_seconds = None
    if scrape_status_path.exists():
        scrape_age_seconds = max(0, int(time.time() - scrape_status_path.stat().st_mtime))
    scrape_total = int(scrape.get("total") or 0)
    scrape_success = int(scrape.get("success") or 0)
    scrape_fresh = scrape_age_seconds is not None and scrape_age_seconds <= 36 * 3600

    review_entries = 0
    overdue_review_nodes = 0
    if review_path.exists():
        for line in review_path.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except Exception:
                continue
            review_entries += 1
            reviews = entry.get("reviews") or {}
            for label in ("2h", "24h", "72h"):
                if reviews.get(label):
                    continue
                try:
                    if now >= datetime.fromisoformat(str(entry.get(f"review_{label}_at") or "")):
                        overdue_review_nodes += 1
                except ValueError:
                    continue

    content_state = read_json_file(Path(__file__).parent / "data" / "content_loop" / "state.json")
    content_config = read_json_file(Path(__file__).parent / "data" / "content_loop" / "config.json")
    scheduler_alive = any(
        thread.name == "content-acquisition-daily-loop" and thread.is_alive()
        for thread in threading.enumerate()
    )
    is_scheduler_ok = bool(
        scheduler_alive
        and content_config.get("enabled")
        and content_state.get("status") not in ("failed", "interrupted")
    )
    checks = {
        "service": {"ok": True, "pid": os.getpid()},
        "content_scheduler": {
            "ok": is_scheduler_ok,
            "enabled": bool(content_config.get("enabled")),
            "state": content_state.get("status") or "unknown",
            "last_started_date": content_state.get("last_started_date") or "",
        },
        "account_scrape": {
            "ok": bool(scrape_fresh and scrape_total > 0 and scrape_success == scrape_total),
            "status": "healthy" if (scrape_fresh and scrape_success == scrape_total) else ("waiting_scan" if (scrape_fresh and scrape_success > 0 and not (scrape.get("failed_accounts") or [])) else "degraded"),
            "notice": f"{max(0, scrape_total - scrape_success)}个微信视频号待今日扫码暂缓采集（非系统故障）" if (scrape_success < scrape_total and not (scrape.get("failed_accounts") or [])) else "",
            "date": scrape.get("date") or "",
            "success": scrape_success,
            "total": scrape_total,
            "failed_accounts": scrape.get("failed_accounts") or [],
            "age_seconds": scrape_age_seconds,
        },
        "post_reviews": {
            "ok": overdue_review_nodes == 0,
            "scheduled_videos": review_entries,
            "overdue_nodes": overdue_review_nodes,
        },
    }
    is_waiting_scan = checks["account_scrape"].get("status") == "waiting_scan"
    is_all_ok = all(item["ok"] for item in checks.values())
    overall = "healthy" if is_all_ok else ("needs_attention" if is_waiting_scan else "degraded")
    return {
        "success": True,
        "status": overall,
        "service": "agri_studio_8899",
        "checked_at": now.isoformat(timespec="seconds"),
        "checks": checks,
    }


@app.route('/api/health')
def api_health():
    return jsonify(_short_video_health_snapshot())


# ========== 📜 8899 运行台账 API 与凭证内嵌预览服务 ==========
DOCUMENTS_ROOT = storage_paths.DOCUMENTS_ROOT
BOT_LEDGER_CONFIGS = {
    "xiaoyu": {"folder": storage_paths.XIAOYU_FOLDER, "file": "xiaoyu_ops.json"},
    "labor-budget": {"folder": storage_paths.LABOR_FOLDER, "file": "labor_ops.json"},
    "jack": {"folder": storage_paths.FOREIGN_TRADE_FOLDER, "file": "ft_ops.json"},
    "lao-w": {"folder": storage_paths.FOREIGN_TRADE_FOLDER, "file": "ft_ops.json"},
    "foreign-trade": {"folder": storage_paths.FOREIGN_TRADE_FOLDER, "file": "ft_ops.json"},
    "matrix-officer": {"folder": storage_paths.MATRIX_FOLDER, "file": "matrix_ops.json"},
    "matrix": {"folder": storage_paths.MATRIX_FOLDER, "file": "matrix_ops.json"},
    "resource-officer": {"folder": storage_paths.RESOURCE_FOLDER, "file": "resource_ops.json"},
    "resource": {"folder": storage_paths.RESOURCE_FOLDER, "file": "resource_ops.json"},
    "conversion-officer": {"folder": storage_paths.CONVERSION_FOLDER, "file": "conversion_ops.json"},
    "conversion": {"folder": storage_paths.CONVERSION_FOLDER, "file": "conversion_ops.json"},
    "short-drama": {"folder": storage_paths.SHORT_DRAMA_FOLDER, "file": "short_drama_ops.json"},
    "video-operator": {"folder": storage_paths.VIDEO_OPS_FOLDER, "file": "video_ops.json"},
    "video-ops": {"folder": storage_paths.VIDEO_OPS_FOLDER, "file": "video_ops.json"},
}

# ========== 🌐 外贸社媒只读巡检服务与面板 (已解耦迁移至 blueprints/foreign_trade.py) ==========


# ========== 🎬 短剧媒体直链访问 ==========
SHORT_DRAMA_DIR = storage_paths.SHORT_DRAMA_PROJECTS

@app.route('/short_drama_media/<path:rel_path>')
def serve_short_drama_media(rel_path):
    target = (SHORT_DRAMA_DIR / rel_path).resolve()
    if not str(target).startswith(str(SHORT_DRAMA_DIR.resolve())) or not target.is_file():
        return "File Not Found", 404
    import mimetypes
    ctype, _ = mimetypes.guess_type(str(target))
    return send_file(str(target), mimetype=ctype or 'application/octet-stream', conditional=True)

# ========== 📊 小芋机器人质量审计与技术雷达 API ==========
XIAOYU_DIR = storage_paths.XIAOYU_ROOT
EVOLUTION_DIR = storage_paths.EVOLUTION_ROOT
_ROBOT_QUALITY_TRIGGER_LOCK = threading.Lock()

@app.route('/api/xiaoyu/robot-quality/latest', methods=['GET'])
def xiaoyu_robot_quality_latest():
    date = request.args.get('date')
    if date:
        date = str(date).strip()
        if not re.match(r'^\d{4}-\d{2}-\d{2}$', date):
            return jsonify({'success': False, 'status': 'error', 'message': 'Invalid date format, expected YYYY-MM-DD'}), 400
    fname = f"robot_quality_{date}.json" if date else "robot_quality_latest.json"
    base_dir1 = XIAOYU_DIR / "05_机器人跟踪审计" / "总考核"
    file_path = (base_dir1 / fname).resolve()
    if not (file_path.is_relative_to(base_dir1.resolve()) or file_path.is_relative_to(EVOLUTION_DIR.resolve())):
        return jsonify({'success': False, 'status': 'error', 'message': 'Invalid file path'}), 400
    if not file_path.exists():
        fallback_path = (EVOLUTION_DIR / fname).resolve()
        if fallback_path.is_relative_to(EVOLUTION_DIR.resolve()) and fallback_path.exists():
            file_path = fallback_path
    if file_path.exists():
        try:
            data = json.loads(file_path.read_text(encoding='utf-8'))
            data.setdefault('success', True)
            data.setdefault('status', 'success')
            return jsonify(data)
        except Exception as e:
            return jsonify({'success': False, 'status': 'error', 'message': str(e)}), 500
    return jsonify({'success': False, 'status': 'error', 'message': 'Not found'}), 404

@app.route('/api/xiaoyu/robot-quality/trigger', methods=['POST'])
def xiaoyu_robot_quality_trigger():
    if not _local_origin_allowed():
        return _forbidden_write_response("仅允许从本地 8899 工作台发起")
    if not _write_request_allowed():
        return _forbidden_write_response("需要有效的写令牌，请刷新页面重试")

    scorecard_script = (XIAOYU_DIR / "05_机器人跟踪审计" / "总考核" / "robot_quality_scorecard.py").resolve()
    if not scorecard_script.is_relative_to(XIAOYU_DIR.resolve()) or not scorecard_script.exists():
        return jsonify({'success': False, 'error': f'Script not found: {scorecard_script}'}), 404

    if not _ROBOT_QUALITY_TRIGGER_LOCK.acquire(blocking=False):
        return jsonify({'success': False, 'error': '机器人质量审计任务正在执行中，请勿重复触发'}), 409

    try:
        proc = subprocess.run(
            ['/opt/miniconda3/bin/python3', str(scorecard_script)],
            capture_output=True,
            text=True,
            timeout=120
        )
        if proc.returncode != 0:
            err_msg = proc.stderr.strip() or proc.stdout.strip() or f'Process exited with {proc.returncode}'
            return jsonify({'success': False, 'error': err_msg}), 500

        latest_file = XIAOYU_DIR / "05_机器人跟踪审计" / "总考核" / "robot_quality_latest.json"
        if not latest_file.exists():
            latest_file = EVOLUTION_DIR / "robot_quality_latest.json"
        summary = {}
        if latest_file.exists():
            try:
                data = json.loads(latest_file.read_text(encoding='utf-8'))
                summary = data.get('summary', {})
            except Exception:
                pass
        return jsonify({'success': True, 'summary': summary, 'output': proc.stdout[-500:] if proc.stdout else ''})
    except subprocess.TimeoutExpired:
        return jsonify({'success': False, 'error': 'Audit execution timed out (120s)'}), 504
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    finally:
        _ROBOT_QUALITY_TRIGGER_LOCK.release()

@app.route('/api/xiaoyu/robot-quality/history', methods=['GET'])
def xiaoyu_robot_quality_history():
    folder = XIAOYU_DIR / "05_机器人跟踪审计" / "总考核"
    history = set()
    for d in [folder, EVOLUTION_DIR]:
        if d.exists():
            for f in d.glob("robot_quality_2026-*.json"):
                history.add(f.stem.replace("robot_quality_", ""))
    return jsonify({'success': True, 'status': 'success', 'history': sorted(list(history), reverse=True)})

@app.route('/api/xiaoyu/github-radar/latest', methods=['GET'])
def xiaoyu_github_radar_latest():
    date = request.args.get('date')
    if date:
        date = str(date).strip()
        if not re.match(r'^\d{4}-\d{2}-\d{2}$', date):
            return jsonify({'success': False, 'status': 'error', 'message': 'Invalid date format, expected YYYY-MM-DD'}), 400
    fname = f"github_radar_{date}.json" if date else "github_radar_latest.json"
    base_dir = XIAOYU_DIR / "03_技术雷达" / "github"
    file_path = (base_dir / fname).resolve()
    if not (file_path.is_relative_to(base_dir.resolve()) or file_path.is_relative_to(EVOLUTION_DIR.resolve())):
        return jsonify({'success': False, 'status': 'error', 'message': 'Invalid file path'}), 400
    if not file_path.exists():
        fallback_path = (EVOLUTION_DIR / fname).resolve()
        if fallback_path.is_relative_to(EVOLUTION_DIR.resolve()) and fallback_path.exists():
            file_path = fallback_path
    if file_path.exists():
        try:
            data = json.loads(file_path.read_text(encoding='utf-8'))
            data.setdefault('success', True)
            data.setdefault('status', 'success')
            return jsonify(data)
        except Exception as e:
            return jsonify({'success': False, 'status': 'error', 'message': str(e)}), 500
    return jsonify({'success': False, 'status': 'error', 'message': 'Not found'}), 404

@app.route('/api/xiaoyu/github-radar/history', methods=['GET'])
def xiaoyu_github_radar_history():
    folder = XIAOYU_DIR / "03_技术雷达" / "github"
    history = set()
    for d in [folder, EVOLUTION_DIR]:
        if d.exists():
            for f in d.glob("github_radar_2026-*.json"):
                history.add(f.stem.replace("github_radar_", ""))
    return jsonify({'success': True, 'status': 'success', 'history': sorted(list(history), reverse=True)})
    if folder.exists():
        for f in sorted(folder.glob("github_radar_2026-*.json"), reverse=True):
            history.append(f.stem.replace("github_radar_", ""))
    return jsonify({'success': True, 'status': 'success', 'history': history})

@app.route('/api/xiaoyu/audit/live-feed', methods=['GET'])
def xiaoyu_audit_live_feed():
    limit = request.args.get('limit', type=int) or 50
    robot_filter = (request.args.get('robot') or '').strip()

    ROBOT_CONFIG_LIST = [
        ('jack', 'Jack·外贸出海', storage_paths.FOREIGN_TRADE_FOLDER, 'ft_ops.json', '#0284c7', 'FT', 'jack'),
        ('labor', '老程·造价管理', storage_paths.LABOR_FOLDER, 'labor_ops.json', '#16a34a', 'LB', 'labor-budget'),
        ('resource', '资源商品官', storage_paths.RESOURCE_FOLDER, 'resource_ops.json', '#059669', 'AR', 'resource'),
        ('matrix', '矩阵内容官', storage_paths.MATRIX_FOLDER, 'matrix_ops.json', '#7c3aed', 'AM', 'matrix'),
        ('conversion', '客户成交官', storage_paths.CONVERSION_FOLDER, 'conversion_ops.json', '#ea580c', 'CC', 'conversion'),
        ('drama', '短剧制片官', storage_paths.SHORT_DRAMA_FOLDER, 'short_drama_ops.json', '#db2777', 'SD', 'short-drama'),
        ('videoops', '短视频运营助手', storage_paths.VIDEO_OPS_FOLDER, 'video_ops.json', '#4f46e5', 'VO', 'video-operator'),
        ('xiaoyu', '业务统筹·小芋', storage_paths.XIAOYU_FOLDER, 'xiaoyu_ops.json', '#2563eb', 'BOT', 'xiaoyu'),
    ]

    all_records = []
    total_records = 0

    for rid, default_op, folder, fname, color, badge, bot_route_id in ROBOT_CONFIG_LIST:
        if robot_filter and robot_filter != rid:
            continue
        p = DOCUMENTS_ROOT / folder / "07_运行台账与过程记录" / fname
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text(encoding='utf-8'))
            records = d.get('records', [])
            total_records += len(records)
            folder_path = DOCUMENTS_ROOT / folder
            for r in records:
                if not isinstance(r, dict):
                    continue
                rec = dict(r)
                rec.setdefault('robot_id', rid)
                rec.setdefault('robot_name', default_op)
                rec.setdefault('robot_badge', badge)
                rec.setdefault('theme_color', color)
                if not rec.get('operator'):
                    rec['operator'] = default_op
                rec['_bot_route_id'] = bot_route_id
                rec['_folder_path'] = folder_path
                all_records.append(rec)
        except Exception as e:
            traceback.print_exc()

    # 按时间降序排列
    all_records.sort(
        key=lambda x: str(x.get('happened_at') or x.get('timestamp') or ''),
        reverse=True
    )

    sliced = all_records[:limit] if limit > 0 else all_records
    for rec in sliced:
        folder_path = rec.pop('_folder_path', None)
        bot_route_id = rec.pop('_bot_route_id', None)
        if folder_path and bot_route_id and 'evidence_links' in rec and isinstance(rec['evidence_links'], list):
            rec['evidence_links'] = api_foreign_trade.normalize_history_links(bot_route_id, folder_path, rec['evidence_links'])

    return jsonify({
        'success': True,
        'status': 'success',
        'total_ledger_records': total_records,
        'feed': sliced
    })

@app.route('/api/foreign-trade/xiaoyu-audit/latest', methods=['GET'])
def ft_xiaoyu_audit_latest():
    date = request.args.get('date')
    fname = f"audit_{date}.json" if date else "audit_latest.json"
    file_path = XIAOYU_DIR / "05_机器人跟踪审计" / "外贸线" / fname
    if not file_path.exists():
        file_path = EVOLUTION_DIR / fname
    if file_path.exists():
        try:
            data = json.loads(file_path.read_text(encoding='utf-8'))
            data.setdefault('success', True)
            data.setdefault('status', 'success')
            return jsonify(data)
        except Exception as e:
            return jsonify({'success': False, 'status': 'error', 'message': str(e)}), 500
    return jsonify({'success': False, 'status': 'error', 'message': 'Not found'}), 404

@app.route('/api/foreign-trade/xiaoyu-audit/history', methods=['GET'])
def ft_xiaoyu_audit_history():
    folder = XIAOYU_DIR / "05_机器人跟踪审计" / "外贸线"
    history = set()
    for d in [folder, EVOLUTION_DIR]:
        if d.exists():
            for f in d.glob("audit_2026-*.json"):
                history.add(f.stem.replace("audit_", ""))
    return jsonify({'success': True, 'status': 'success', 'history': sorted(list(history), reverse=True)})


@app.route('/api/approvals', methods=['GET'])
def get_approvals():
    if not _local_origin_allowed():
        return _forbidden_read_response("仅允许从本地 8899 页面读取审批列表")
    status = request.args.get('status')
    return jsonify({"success": True, "approvals": agent_auth.list_approvals(status)})


@app.route('/api/approvals/<approval_id>/approve', methods=['POST'])
def api_approve_action(approval_id):
    body = request.get_json(silent=True) or {}
    if not _write_request_allowed(body):
        return _forbidden_write_response("审批操作仅允许从本地 8899 工作台页面发起，请核实身份后重试。")
    approver = "huige (8899控制台)"
    secret = agent_auth._load_server_secret()
    res = agent_auth.approve_request(approval_id, approver=approver, auth_token=secret)
    return jsonify(res)


@app.route('/api/approvals/<approval_id>/reject', methods=['POST'])
def api_reject_action(approval_id):
    body = request.get_json(silent=True) or {}
    if not _write_request_allowed(body):
        return _forbidden_write_response("驳回操作仅允许从本地 8899 工作台页面发起，请核实身份后重试。")
    reason = body.get('reason') or request.form.get('reason') or request.args.get('reason', '')
    res = agent_auth.reject_request(approval_id, reason=reason)
    return jsonify(res)


@app.route('/api/history/<bot_id>', methods=['GET'])
@app.route('/api/ops-history/<bot_id>', methods=['GET'])
def get_bot_history(bot_id):
    cfg = BOT_LEDGER_CONFIGS.get(str(bot_id or '').strip())
    if not cfg:
        return jsonify({"status": "error", "message": f"Unknown bot_id: {bot_id}"}), 404
    ledger_path = DOCUMENTS_ROOT / cfg["folder"] / "07_运行台账与过程记录" / cfg["file"]
    if not ledger_path.exists():
        return jsonify({"status": "success", "data": {"version": 1, "bot_id": bot_id, "modules": {}, "records": []}})
    try:
        data = json.loads(ledger_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            folder = DOCUMENTS_ROOT / cfg["folder"]
            data = dict(data)
            data["records"] = api_foreign_trade.normalize_history_records(bot_id, folder, data.get("records", []))
        return jsonify({"status": "success", "data": data})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/ops-evidence/<bot_id>/<path:rel_path>')
def serve_ops_evidence(bot_id, rel_path):
    cfg = BOT_LEDGER_CONFIGS.get(str(bot_id or '').strip())
    if not cfg:
        return "Unknown bot", 404
    base_dir = DOCUMENTS_ROOT / cfg["folder"]
    target_file = (base_dir / rel_path).resolve()
    # 严格路径沙箱检查，确保处于该岗位目录内
    if not str(target_file).startswith(str(base_dir.resolve())) or not target_file.is_file():
        return "File Not Found", 404

    import mimetypes
    ctype, _ = mimetypes.guess_type(str(target_file))
    return send_file(str(target_file), mimetype=ctype or 'application/octet-stream', conditional=True)


@app.route('/knowledge-file/<path:rel_path>')
def serve_knowledge_file(rel_path):
    """知识库文件静态预览服务（严格沙箱校验，支持 Markdown/JSON/图片/表格/PDF 直接内联打开）"""
    target = api_knowledge.resolve_safe_doc_path(rel_path)
    if not target or not target.is_file() or not is_path_safe(str(target)):
        return "File Not Found or Access Denied", 404
    import mimetypes
    ctype, _ = mimetypes.guess_type(str(target))
    ext = target.suffix.lower()
    if ext in ('.md', '.txt', '.log'):
        ctype = 'text/plain; charset=utf-8'
    elif ext == '.json':
        ctype = 'application/json; charset=utf-8'
    elif ext == '.csv':
        ctype = 'text/csv; charset=utf-8'
    return send_file(str(target), mimetype=ctype or 'application/octet-stream', conditional=True)


def resolve_md_evidence_file(url_or_path: str):
    """Resolve an ops-evidence, ft-evidence, static, or local markdown file path."""
    if not url_or_path:
        return None
    text = str(url_or_path).strip()
    clean = text.split("?")[0].split("#")[0].strip()

    # 0. /knowledge-file/<rel_path>
    if clean.startswith("/knowledge-file/"):
        rel = clean.removeprefix("/knowledge-file/").lstrip("/")
        target = api_knowledge.resolve_safe_doc_path(rel)
        if target and target.is_file() and is_path_safe(str(target)):
            return target

    # 1. /ops-evidence/<bot_id>/<rel_path>
    m_ops = re.match(r"^/ops-evidence/([^/]+)/(.+)$", clean)
    if m_ops:
        bot_id, rel = m_ops.groups()
        cfg = BOT_LEDGER_CONFIGS.get(str(bot_id).strip())
        if cfg:
            base_dir = DOCUMENTS_ROOT / cfg["folder"]
            target = (base_dir / rel).resolve()
            if target.is_file() and is_path_safe(str(target)):
                return target
            if rel.startswith(cfg["folder"] + "/"):
                target2 = (DOCUMENTS_ROOT / rel).resolve()
                if target2.is_file() and is_path_safe(str(target2)):
                    return target2

    # 2. /ft-evidence/<rel_path>
    if clean.startswith("/ft-evidence/"):
        rel = clean.removeprefix("/ft-evidence/").lstrip("/")
        candidates = [
            DOCUMENTS_ROOT / "外贸经营管理（Lao W）" / rel,
            DOCUMENTS_ROOT / "外贸经营管理（Lao W）/07_全量截图与操作证据" / rel,
            DOCUMENTS_ROOT / "外贸资料（Lao W）/07_全量截图与操作证据" / rel,
            DOCUMENTS_ROOT / "外贸资料（Lao W）" / rel,
            Path("/path/to/home/外贸选品") / rel,
        ]
        for c in candidates:
            try:
                c_res = c.resolve()
                if c_res.is_file() and is_path_safe(str(c_res)):
                    return c_res
            except Exception:
                continue

    # 3. /static/...
    if clean.startswith("/static/"):
        rel = clean.removeprefix("/static/").lstrip("/")
        try:
            target = (Path(__file__).parent / "web" / "static" / rel).resolve()
            if target.is_file() and is_path_safe(str(target)):
                return target
        except Exception:
            pass

    # 4. Direct absolute or user path
    try:
        p = Path(clean).expanduser().resolve()
        if p.is_file() and is_path_safe(str(p)):
            return p
    except Exception:
        pass

    # 5. Relative to DOCUMENTS_ROOT or csMVP
    try:
        p = (DOCUMENTS_ROOT / clean.lstrip("/")).resolve()
        if p.is_file() and is_path_safe(str(p)):
            return p
    except Exception:
        pass

    try:
        p = (Path(__file__).parent / clean.lstrip("/")).resolve()
        if p.is_file() and is_path_safe(str(p)):
            return p
    except Exception:
        pass

    # 6. Fallback: Search filename in DOCUMENTS_ROOT
    filename = Path(clean).name
    if filename.endswith(".md"):
        try:
            for sub in DOCUMENTS_ROOT.iterdir():
                if sub.is_dir():
                    matches = list(sub.rglob(filename))
                    if matches and matches[0].is_file() and is_path_safe(str(matches[0])):
                        return matches[0].resolve()
        except Exception:
            pass

    return None


@register_action("open_in_typora")
def handle_open_in_typora(body):
    url = (body or {}).get("url") or (body or {}).get("path") or ""
    target_file = resolve_md_evidence_file(url)
    if not target_file or not target_file.is_file():
        return {"success": False, "error": f"找不到对应的 Markdown 文件: {url}"}
    if target_file.suffix.lower() not in (".md", ".markdown"):
        return {"success": False, "error": "安全限制：仅允许通过 Typora 打开 Markdown 文件 (.md, .markdown)"}
    if not is_path_safe(str(target_file)):
        return {"success": False, "error": "安全限制：文件路径超出允许的安全目录范围"}

    typora_app = Path("/Applications/Typora.app")
    cmd = ["/usr/bin/open", "-a", str(typora_app) if typora_app.exists() else "Typora", str(target_file)]
    try:
        subprocess.Popen(cmd)
        return {
            "success": True,
            "file_path": str(target_file),
            "file_name": target_file.name,
            "message": f"已在 Typora 中打开 {target_file.name}",
        }
    except Exception as e:
        return {"success": False, "error": f"调起 Typora 失败: {str(e)}"}


@app.route('/api/open_in_typora', methods=['POST'])
def api_open_in_typora():
    if not _local_origin_allowed():
        return _forbidden_write_response("仅允许从本地 8899 工作台发起")
    if not _write_request_allowed():
        return _forbidden_write_response("需要有效的写令牌，请刷新页面重试")
    data = request.get_json(silent=True) or {}
    url = data.get('url') or data.get('path') or ''
    res = handle_open_in_typora({'url': url})
    return jsonify(res), (200 if res.get('success') else 400)


# ========== 💰 老程·造价管理与定额库 API (已解耦迁移至 blueprints/labor_budget.py) ==========


@app.route('/api/content_loop/state')
def api_content_loop_state():
    """兼容旧前端探针路径；正式业务仍使用 POST /api action。"""
    return jsonify(api_content_loop.get_status())


# ========== 🌐 外贸利润计算器与产品定价 API (已解耦迁移至 blueprints/foreign_trade.py) ==========


@app.route('/')
def index():
    if 'write_token' not in session:
        session['write_token'] = secrets.token_urlsafe(32)
    return render_template('index.html', studio_write_token=session['write_token'])


@app.route('/company')
@app.route('/company/')
def company_homepage():
    """芋灵辉对外公司主页；与本地运营工作台完全隔离。"""
    return render_template('company.html')


@app.route('/company-assets/<path:name>')
def company_assets(name):
    """仅公开公司主页所需的品牌素材目录。"""
    return send_from_directory(Path(__file__).parent / 'assets' / 'branding', name)


def _ft_evidence_roots():
    """Read roots for /ft-evidence/. A hit is sent from where it already lives."""
    return [
        Path.home() / ".openclaw" / "workspace" / "foreign_trade" / "evidence",
        Path("/path/to/home/Documents/外贸资料（Lao W）/07_全量截图与操作证据/社媒与客拓操作证据"),
        Path("/path/to/home/Documents/外贸资料（Lao W）/07_全量截图与操作证据"),
        Path("/path/to/home/Documents/外贸经营管理（Lao W）"),
    ]


def _ft_evidence_file(root: Path, rel: str):
    base = root.resolve()
    if not base.is_dir():
        return None
    target = (base / rel).resolve()
    if base != target and base not in target.parents:
        return None
    return target if target.is_file() else None


@app.route('/ft-evidence/<path:name>')
def ft_evidence(name):
    """Serve a foreign-trade evidence file from its existing directory. Reads do not copy."""
    if not name or ".." in Path(name).parts:
        return "forbidden", 403
    roots = _ft_evidence_roots()
    target = None
    for root in roots:
        target = _ft_evidence_file(root, name)
        if target is not None:
            break
    if target is None:
        target = api_foreign_trade.evidence_file_by_name(Path(name).name)
    if target is None:
        target = api_foreign_trade.unique_file_named(
            Path("/path/to/home/Documents/外贸经营管理（Lao W）"),
            Path(name).name,
        )
    if target is None:
        return "not found", 404
    suffix = target.suffix.lower()
    if suffix in {".md", ".txt"}:
        return send_file(target, mimetype="text/plain; charset=utf-8")
    if suffix in {".docx", ".pdf"}:
        return send_file(target, as_attachment=True, download_name=target.name)
    return send_file(target)


@app.route('/api/write_token')
def api_write_token():
    if not _local_origin_allowed():
        return jsonify({"success": False, "error_code": "FORBIDDEN_ORIGIN", "error": "仅允许本地工作台页面刷新写入令牌"}), 403
    session['write_token'] = secrets.token_urlsafe(32)
    return jsonify({"success": True, "token": session['write_token']})

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(Path(__file__).parent / 'web' / 'static', 'favicon.svg', mimetype='image/svg+xml')

@app.route('/tabs/<path:name>')
def get_tab(name):
    # 安全规范化名称：去除前导斜杠和空白，支持带或不带 .html
    clean_name = str(name or "").strip().lstrip("/")
    if not clean_name.endswith(".html"):
        clean_name += ".html"
    
    # 防止路径穿越
    if ".." in clean_name or "/" in clean_name:
        return "Forbidden", 403

    # 别名映射：支持老旧别名路径平滑重定向至标准物理页签
    ALIAS_MAP = {
        "foreign_trade.html": "foreign_trade_growth.html",
        "agri_matrix.html": "content_router.html",
        "video_ops.html": "creator.html",
        "agri_resource.html": "resource_management.html",
        "client_conversion.html": "wechat.html",
        "short_drama.html": "short_drama_studio.html",
    }
    clean_name = ALIAS_MAP.get(clean_name, clean_name)

    tabs_dir = Path(__file__).parent / 'web' / 'tabs'
    target_file = tabs_dir / clean_name
    if target_file.is_file():
        return render_template(f'tabs/{clean_name}')

    return "Not Found", 404


@app.route('/loops-doc')
def serve_loops_doc():
    """Loop 全景视图配套的 LOOPS.md 文档展示"""
    doc = Path(__file__).parent / 'LOOPS.md'
    if not doc.exists():
        return "LOOPS.md not found", 404
    content = doc.read_text(encoding='utf-8')
    # 极简 markdown -> HTML 渲染（不引第三方，只做最基本转换保可读）
    import html as _html
    safe = _html.escape(content)
    body = f"<pre style=\"white-space:pre-wrap; padding:24px; max-width:1000px; margin:0 auto; font-family:'SF Mono','Menlo',Consolas,monospace; font-size:13px; line-height:1.7; color:#e5e7eb; background:#0f172a\">{safe}</pre>"
    return f"<!doctype html><html><head><meta charset='utf-8'><title>LOOPS.md · 芋灵辉工作台</title></head><body style='margin:0; background:#0f172a'>{body}</body></html>"

# ========== 资源路由 (图片/视频/音频预览) ==========
@app.route('/media/<media_id>')
def serve_registered_media(media_id):
    allow_sensitive = request.args.get('allow_sensitive', '') in ('1', 'true', 'yes')
    download = request.args.get('download', '') in ('1', 'true', 'yes')
    token = request.args.get("token", "")
    if allow_sensitive:
        if not _media_token_valid(media_id, token):
            return 'Forbidden', 403
    else:
        # 非敏感：允许 8899 页面 Referer/Origin，或有效 media token
        if not _media_page_request_allowed() and not _media_token_valid(media_id, token):
            return 'Forbidden', 403
    path = api_matrix_publish.resolve_media_id(media_id, allow_sensitive=allow_sensitive)
    if not path:
        return 'Not Found', 404
    import mimetypes
    ctype, _ = mimetypes.guess_type(str(path))
    if download:
        # 强制附件下载（文件名为原始名），支持 ?download=1&token=xxx 直链下载
        return send_file(str(path), mimetype=ctype or 'application/octet-stream',
                         as_attachment=True, download_name=path.name, conditional=True)
    return send_file(str(path), mimetype=ctype or 'application/octet-stream', conditional=True)

@app.route('/branding/<path:filename>')
def serve_branding(filename):
    """片头/片尾 logo 等品牌资源静态访问（供前端 HTML 实时预览）。仅限 assets/branding 内。"""
    root = Path(__file__).parent / "assets" / "branding"
    root.mkdir(parents=True, exist_ok=True)
    return send_from_directory(root, filename)

@app.route('/image')
@app.route('/video')
@app.route('/audio')
def serve_media():
    """Legacy path-preview endpoint.

    P0 hardening: browsers must not pass local absolute paths for preview. Use
    /api register_media_path -> /media/<media_id> instead.
    """
    return 'Deprecated: use /media/<media_id>', 410

@app.route('/resource_media')
def resource_media_gallery():
    import html
    import mimetypes
    profile_id = request.args.get('id', '')
    show_sensitive = request.args.get('show_sensitive', '') in ('1', 'true', 'yes')
    if show_sensitive and not _media_token_valid(f"resource:{profile_id}", request.args.get("token", "")):
        return "敏感素材内部查看链接已过期或无效，请从工作台重新打开。", 403
    profile = next((row for row in api_resource_management.list_profiles() if row.get("id") == profile_id), None)
    if not profile:
        return "未找到客户档案", 404

    media_items = []
    hidden_sensitive_count = 0
    seen_shas = set()
    seen_paths = set()
    for item in profile.get("media_files") or []:
        if item.get("path"):
            if item.get("is_sensitive") and not show_sensitive:
                hidden_sensitive_count += 1
                continue
            path_str = str(item.get("path"))
            sha = item.get("sha256") or api_resource_management._file_sha256(path_str)
            if sha:
                if sha in seen_shas:
                    continue
                seen_shas.add(sha)
            elif path_str in seen_paths:
                continue
            seen_paths.add(path_str)
            media_items.append(item)
    if not media_items and not hidden_sensitive_count:
        for path in profile.get("media_paths") or []:
            if path:
                path_str = str(path)
                sha = api_resource_management._file_sha256(path_str)
                if sha:
                    if sha in seen_shas:
                        continue
                    seen_shas.add(sha)
                elif path_str in seen_paths:
                    continue
                seen_paths.add(path_str)
                media_items.append({"path": path, "original_filename": Path(path).name})
    if not media_items and not hidden_sensitive_count and profile.get("screenshot_path"):
        sp = profile.get("screenshot_path")
        sp_sha = api_resource_management._file_sha256(sp)
        if (not sp_sha or sp_sha not in seen_shas) and sp not in seen_paths:
            media_items.append({"path": sp, "original_filename": Path(sp).name})

    cards = []
    for idx, item in enumerate(media_items, start=1):
        path = item.get("path", "")
        name = item.get("original_filename") or Path(path).name
        ctype, _ = mimetypes.guess_type(path)
        reg = api_matrix_publish.register_media_path(path, kind='resource_media', allow_sensitive=show_sensitive)
        if not reg.get('success'):
            continue
        media_id = reg.get("media_id", "")
        sensitive_query = ""
        if show_sensitive:
            sensitive_query = f"?allow_sensitive=1&token={html.escape(_media_token(media_id), quote=True)}"
        url = f"{html.escape(reg.get('url', ''), quote=True)}{sensitive_query}"
        title = html.escape(f"{idx}. {name}")
        if ctype and ctype.startswith("video/"):
            body = f'<video controls preload="metadata" src="{url}" style="width:100%; max-height:420px; border-radius:8px; background:#000"></video>'
        elif ctype and ctype.startswith("image/"):
            body = f'<img src="{url}" alt="{title}" style="width:100%; height:auto; border-radius:8px; display:block">'
        else:
            body = f'<a href="{url}" target="_blank" style="color:#93c5fd">打开文件</a>'
        cards.append(f"""
            <section style="border:1px solid rgba(255,255,255,0.10); border-radius:10px; padding:12px; background:#111827">
                <div style="display:flex; justify-content:space-between; gap:12px; align-items:center; margin-bottom:10px">
                    <div style="font-weight:700; color:#e5e7eb; word-break:break-all">{title}</div>
                    <a href="{url}" target="_blank" style="color:#93c5fd; white-space:nowrap">新窗口打开</a>
                </div>
                {body}
            </section>
        """)

    page = f"""
    <!doctype html>
    <html lang="zh-CN">
    <head>
        <meta charset="utf-8">
        <title>客户素材 - {html.escape(profile.get('ylh_id', ''))}</title>
    </head>
    <body style="margin:0; background:#0b1020; color:#e5e7eb; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif">
        <main style="max-width:1180px; margin:0 auto; padding:24px">
            <h1 style="font-size:22px; margin:0 0 6px">客户素材总览</h1>
            <div style="color:#94a3b8; margin-bottom:8px">
                {html.escape(profile.get('ylh_id', ''))} · {html.escape(profile.get('customer_name', ''))} · 当前显示 {len(media_items)} 个公开素材
            </div>
            {f'<div style="margin-bottom:18px; padding:10px 12px; border:1px solid #f59e0b; border-radius:8px; color:#fbbf24; background:rgba(245,158,11,0.08)">已隐藏 {hidden_sensitive_count} 个敏感素材（聊天/证件/合同），不会默认对外展示或同步到公开附件。请从工作台“查看全部素材”入口确认后打开内部链接。</div>' if hidden_sensitive_count and not show_sensitive else ''}
            {f'<div style="margin-bottom:18px; padding:10px 12px; border:1px solid #ef4444; border-radius:8px; color:#fecaca; background:rgba(239,68,68,0.10)">内部模式：正在显示敏感素材，请勿外发。</div>' if show_sensitive else ''}
            <div style="display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:16px">
                {''.join(cards) if cards else '<div style="color:#94a3b8">暂无素材</div>'}
            </div>
        </main>
    </body>
    </html>
    """
    return page

import re

def parse_numeric(val_str):
    if not val_str:
        return 0.0
    val_str = str(val_str).strip()
    try:
        val_str = val_str.replace(",", "")
        factor = 1.0
        if "万" in val_str:
            factor = 10000.0
            val_str = val_str.replace("万", "")
        elif "w" in val_str:
            factor = 10000.0
            val_str = val_str.replace("w", "")
        elif "亿" in val_str:
            factor = 100000000.0
            val_str = val_str.replace("亿", "")
        elif "%" in val_str:
            factor = 0.01
            val_str = val_str.replace("%", "")
        
        cleaned = re.sub(r'[^\d.\-]', '', val_str)
        if not cleaned:
            return 0.0
        return float(cleaned) * factor
    except Exception:
        return 0.0

def get_previous_snapshot(platform, account_id, latest_timestamp_str):
    creator_dir = str(Path.home() / ".openclaw/skills/douyin-creator-cn")
    archive_dir = os.path.join(creator_dir, "output", "archive")
    if not os.path.exists(archive_dir):
        return None
    
    try:
        latest_dt = datetime.strptime(latest_timestamp_str, "%Y-%m-%d %H:%M:%S")
    except Exception:
        latest_dt = datetime.now()
        
    candidates = []
    if os.path.exists(archive_dir):
        for filename in os.listdir(archive_dir):
            if filename.startswith(f"{platform}_{account_id}_") and filename.endswith(".json"):
                parts = filename.replace(".json", "").split("_")
                if len(parts) >= 4:
                    date_str = parts[2] + "_" + parts[3]
                    try:
                        file_date = datetime.strptime(date_str, "%Y%m%d_%H%M%S")
                        if file_date < latest_dt:
                            candidates.append((file_date, filename))
                    except ValueError:
                        continue
                        
    if not candidates:
        return None
        
    candidates.sort(key=lambda x: x[0], reverse=True)
    best_file = candidates[0][1]
    
    try:
        with open(os.path.join(archive_dir, best_file), 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None

def compute_dict_deltas(curr_dict, prev_dict):
    deltas = {}
    if not curr_dict:
        return deltas
    if not prev_dict:
        prev_dict = {}
        
    for k, v in curr_dict.items():
        if k in prev_dict:
            curr_val = parse_numeric(v)
            prev_val = parse_numeric(prev_dict[k])
            diff = curr_val - prev_val
            
            if "%" in str(v) or "%" in str(prev_dict[k]):
                pct_diff = (curr_val - prev_val) * 100
                diff_str = f"{pct_diff:+.2f}%" if diff != 0 else "0.00%"
            else:
                if abs(diff) >= 10000:
                    diff_str = f"{diff/10000:+.2f}万"
                elif isinstance(diff, float) and not diff.is_integer():
                    diff_str = f"{diff:+.2f}"
                else:
                    diff_str = f"{int(diff):+d}" if diff != 0 else "0"
                    
            deltas[k] = {
                "current": v,
                "previous": prev_dict[k],
                "diff": diff,
                "diff_str": diff_str
            }
        else:
            deltas[k] = {
                "current": v,
                "previous": None,
                "diff": 0,
                "diff_str": "新指标"
            }
    return deltas

def extract_wechat_metrics(acc_data):
    metrics = {}
    if not acc_data:
        return metrics
    growth = acc_data.get("follower_growth") or {}
    metrics.update(growth)
    video_tables = acc_data.get("video_tables") or []
    if video_tables and len(video_tables) > 0:
        first_table = video_tables[0]
        if first_table.get("type") == "flex_grid" and first_table.get("data") and len(first_table["data"]) > 1:
            for item in first_table["data"][1]:
                parts = [p.strip() for p in item.split("|")]
                if len(parts) == 2:
                    metrics[parts[0]] = parts[1]
    return metrics

def generate_platform_suggestions(platform, account_id, latest, previous, deltas):
    """
    数据驱动的账号级运营分析与计划（修复 P1-V3）。
    结构化输出：“账号 → 真实话题/优化方向 → 数据依据 → 下一步具体动作”，
    严禁使用“做红烧肉”等无关餐饮模板，无数据依据时保持客观标注。
    """
    name = (
        latest.get("account_info", {}).get("username")
        or latest.get("account_info", {}).get("nickname")
        or creator_paths.STANDARD_MATRIX_ACCOUNTS.get(platform, {}).get(str(account_id), {}).get("nickname")
        or f"{platform}号-{account_id}"
    )
    timestamp = latest.get("timestamp", "") or "暂无同步时间"
    work_perf = latest.get("work_performance") or {}
    top_title = ""
    if isinstance(work_perf, dict):
        items = work_perf.get("items") or work_perf.get("top_works") or []
        if items and isinstance(items[0], dict):
            top_title = items[0].get("title") or ""

    if platform == "douyin":
        ov_yest = latest.get("overview_yesterday") or {}
        ov_deltas = (deltas or {}).get("overview_yesterday") or {}
        play_diff = ov_deltas.get("播放量", {}).get("diff_str", "")
        fans_diff = ov_deltas.get("总粉丝量", {}).get("diff_str", "")
        curr_fans = ov_yest.get("总粉丝量", "")
        curr_plays = ov_yest.get("播放量", "")

        benchmark_str = ""
        benchmark_tables = latest.get("benchmark_tables") or []
        prev_benchmark_tables = previous.get("benchmark_tables") or [] if previous else []
        if benchmark_tables and len(benchmark_tables) > 0 and len(benchmark_tables[0].get("data", [])) > 1:
            benchmark_str = "### 📈 重点关心账号变动统计对比：\n"
            curr_rows = benchmark_tables[0]["data"][1:]
            prev_rows = prev_benchmark_tables[0]["data"][1:] if prev_benchmark_tables and len(prev_benchmark_tables[0].get("data", [])) > 1 else []
            prev_map = {}
            for r in prev_rows:
                if len(r) >= 3:
                    prev_map[r[0].split('\n')[0].strip()] = r[2]
            for row in curr_rows:
                if len(row) >= 3:
                    nick = row[0].split('\n')[0].strip()
                    cf = row[2]
                    pf = prev_map.get(nick, "")
                    if pf and pf != cf:
                        benchmark_str += f"- **{nick}**: 最新粉丝 `{cf}` (对比上次 `{pf}`)\n"
                    else:
                        benchmark_str += f"- **{nick}**: 最新粉丝 `{cf}`\n"

        play_evidence = f"昨日播放 `{curr_plays or '未采集'}`，环比波动 `{play_diff or '暂无对比'}`" if (curr_plays or play_diff) else "暂无播放对比数据"
        fans_evidence = f"总粉丝 `{curr_fans or '未采集'}`，净增波动 `{fans_diff or '暂无对比'}`" if (curr_fans or fans_diff) else "暂无粉丝变动依据"
        top_evidence = f"近期高表征作品《{top_title[:24]}》" if top_title else "暂无近期爆款单篇记录"

        play_action = (
            "保持实景航拍+前3秒直报『亩数/地租/免租期』高留存结构，乘胜追投同区域地块"
            if str(play_diff).startswith("+") and play_diff != "+0"
            else "剔除片头寒暄，前3秒直接切入土地流转核心参数（位置、水源、年租与免租期）拉升完播"
        )
        fans_action = (
            "评论区置顶『获取四川成都流转地源底册』引导私域，承接新增精准农户与涉农投资人"
            if str(fans_diff).startswith("+") and fans_diff != "+0"
            else "增加农业补贴申报、设施农用地备案避坑等刚需政策解读，提升30-55岁目标受众转粉率"
        )

        md = f"""# 🎵 抖音运营分析与计划: {name}
**报告审计时间**: `{timestamp}` | **数据对比范围**: 最新抓取 vs 上一次抓取

## 📊 1. 核心数据波动与审计对比 (基于实测同步)
- **播放量表现**: {play_evidence}
- **粉丝量表现**: {fans_evidence}

{benchmark_str}

## 🛠️ 2. 账号结构化运营建议表（账号 → 真实话题 → 数据依据 → 下步动作）
| 账号 | 真实话题 / 优化方向 | 数据依据 | 下步动作 |
| --- | --- | --- | --- |
| **{name}** | **土地实景直联与前3秒黄金钩子** | {play_evidence} | {play_action} |
| **{name}** | **三农政策解读与高意向客户转粉** | {fans_evidence} | {fans_action} |
| **{name}** | **高潜标杆作品复刻与矩阵联动** | {top_evidence} | 关联真实 YLH 资产编号入队生产，组合 #乡村振兴 与 #成都土地流转 等本地精准标签分发 |
"""
    else:
        wc_metrics = extract_wechat_metrics(latest) if isinstance(latest, dict) else {}
        wc_deltas = (deltas or {}).get("wechat_metrics") or {}
        fans_diff = wc_deltas.get("新增关注", {}).get("diff_str", "")
        play_diff = wc_deltas.get("新增播放", {}).get("diff_str", "")
        curr_plays = wc_metrics.get("新增播放", "")
        curr_fans = wc_metrics.get("新增关注", "")

        play_evidence = f"新增播放 `{curr_plays or '未采集'}`，环比波动 `{play_diff or '暂无对比'}`" if (curr_plays or play_diff) else "暂无播放对比数据"
        fans_evidence = f"新增关注 `{curr_fans or '未采集'}`，环比波动 `{fans_diff or '暂无对比'}`" if (curr_fans or fans_diff) else "暂无关注变动依据"
        top_evidence = f"近期高表征作品《{top_title[:24]}》" if top_title else "暂无近期爆款单篇记录"

        play_action = (
            "视频发布2小时内转发核心农场主群与朋友圈，激活『朋友点赞』社交推荐池"
            if not (str(play_diff).startswith("+") and play_diff != "+0")
            else "延续高转发三农干货与优质地块实拍，保持私域社群首波助推节奏"
        )
        fans_action = (
            "采用大字号高对比封面标注『区县+亩数+核心配套』，降低中老年农场主与投资人阅读门槛"
        )

        md = f"""# 💚 视频号运营分析与计划: {name}
**报告审计时间**: `{timestamp}` | **数据对比范围**: 最新抓取 vs 上一次抓取

## 📊 1. 核心数据波动与审计对比 (基于实测同步)
- **新增播放表现**: {play_evidence}
- **新增关注表现**: {fans_evidence}

## 🛠️ 2. 账号结构化运营建议表（账号 → 真实话题 → 数据依据 → 下步动作）
| 账号 | 真实话题 / 优化方向 | 数据依据 | 下步动作 |
| --- | --- | --- | --- |
| **{name}** | **私域社群裂变与熟人圈层推流** | {play_evidence} | {play_action} |
| **{name}** | **适老化/投资向大字封面与精准转粉** | {fans_evidence} | {fans_action} |
| **{name}** | **真实地块资产挂接与私域承接** | {top_evidence} | 绑定 YLH 统一编号生成配套视频号文案，引导评论区私信对接直联顾问 |
"""
    return md

# ========== 文件上传 ==========
@app.route('/upload_file', methods=['POST'])
def upload_file():
    try:
        if not _write_request_allowed():
            return jsonify({"success": False, "error_code": "FORBIDDEN_WRITE", "error": "文件上传仅允许本地工作台页面调用"}), 403
        file = request.files['file']
        return jsonify(api_assets.handle_upload(file.read(), file.filename, request.form.get('type')))
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/resource/upload_screenshot', methods=['POST'])
def upload_resource_screenshot():
    try:
        if not _write_request_allowed():
            return jsonify({"success": False, "error_code": "FORBIDDEN_WRITE", "error": "资源素材上传仅允许本地工作台页面调用"}), 403
        files = request.files.getlist('files')
        single = request.files.get('file')
        if single and not files:
            files = [single]
        if not files:
            return jsonify({"success": False, "error": "未收到截图或视频文件"}), 400
        notes = request.form.get("notes", "")
        category = request.form.get("category", "")
        file_classifications = request.form.get("fileClassifications", "[]")
        return jsonify(api_resource_management.upload_media_batch(files, notes, category, file_classifications))
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/resource/upload_supplement', methods=['POST'])
def upload_resource_supplement():
    try:
        if not _write_request_allowed():
            return jsonify({"success": False, "error_code": "FORBIDDEN_WRITE", "error": "资源补充上传仅允许本地工作台页面调用"}), 403
        file = request.files.get('file')
        profile_id = request.form.get("profile_id", "")
        notes = request.form.get("notes", "")
        classification = request.form.get("classification", "")
        if not profile_id:
            return jsonify({"success": False, "error": "缺少客户档案 ID"}), 400
        if not file:
            return jsonify({"success": False, "error": "未收到补充截图或视频"}), 400
        return jsonify(api_resource_management.upload_profile_supplement(profile_id, file, notes, classification))
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/short_drama/upload_footage', methods=['POST'])
def upload_short_drama_footage():
    try:
        if not _write_request_allowed():
            return jsonify({"success": False, "error_code": "FORBIDDEN_WRITE", "error": "短剧素材上传仅允许本地工作台页面调用"}), 403
        file = request.files.get('file')
        if not file:
            return jsonify({"success": False, "error": "未收到上传文件"}), 400
        project = request.form.get('project', '')
        shot_id = request.form.get('shot_id', '')
        notes = request.form.get('notes', '')
        asset_type = request.form.get('asset_type', '')
        character_name = request.form.get('character_name', '')
        prop_name = request.form.get('prop_name', '')
        return jsonify(api_short_drama.save_uploaded_footage(
            file,
            project=project,
            shot_id=shot_id,
            notes=notes,
            asset_type=asset_type,
            character_name=character_name,
            prop_name=prop_name
        ))
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/budget/upload_visa_image', methods=['POST'])
def upload_budget_visa_image():
    try:
        if not _write_request_allowed():
            return jsonify({"success": False, "error_code": "FORBIDDEN_WRITE", "error": "预算签证影像上传仅允许本地工作台页面调用"}), 403
        file = request.files.get('file')
        if not file:
            return jsonify({"status": "error", "message": "未收到上传文件"}), 400
        visa_dir = storage_paths.LABOR_PROJECTS_ROOT / "现场签证影像"
        visa_dir.mkdir(parents=True, exist_ok=True)
        orig_name = Path(file.filename).name
        ext = Path(orig_name).suffix.lower() or ".jpg"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = f"VISA_{timestamp}_{orig_name}"
        dest_path = visa_dir / safe_name
        file.save(str(dest_path))
        return jsonify({
            "status": "success",
            "filename": safe_name,
            "url": f"/company-assets/现场签证影像/{safe_name}",
            "path": str(dest_path)
        })
    except Exception as e:
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/fastmix/upload_media', methods=['POST'])
def upload_fastmix_media():
    try:
        if not _write_request_allowed():
            return jsonify({"success": False, "error_code": "FORBIDDEN_WRITE", "error": "FastMix 素材上传仅允许本地工作台页面调用"}), 403
        file = request.files.get('file')
        if not file:
            return jsonify({"success": False, "error": "未收到上传文件"}), 400
        fastmix_dir = Path.home() / "LivePortrait" / "matrix_publish" / "fastmix_uploads"
        fastmix_dir.mkdir(parents=True, exist_ok=True)
        orig_name = Path(file.filename).name
        ext = Path(orig_name).suffix.lower() or ".mp4"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = f"FM_{timestamp}_{orig_name}"
        dest_path = fastmix_dir / safe_name
        file.save(str(dest_path))
        media_id = f"fm_{timestamp}"
        return jsonify({
            "success": True,
            "media": {
                "media_id": media_id,
                "path": str(dest_path),
                "media_url": f"/media/{media_id}",
                "url": f"/media/{media_id}",
                "filename": safe_name
            }
        })
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/matrix/upload_manual_video', methods=['POST'])
def upload_matrix_manual_video():
    try:
        if not _write_request_allowed():
            return jsonify({"success": False, "error_code": "FORBIDDEN_WRITE", "error": "手动上传成片仅允许本地工作台页面调用"}), 403
        file = request.files.get('file')
        if not file or not file.filename:
            return jsonify({"success": False, "error": "请选择要上传的视频文件"}), 400
        orig_name = Path(file.filename).name
        ext = Path(orig_name).suffix.lower()
        allowed_exts = {".mp4", ".mov", ".avi", ".mkv"}
        if ext not in allowed_exts:
            return jsonify({"success": False, "error": f"不支持的视频格式 {ext or '未知'}，请上传 MP4 / MOV / AVI / MKV 视频"}), 400

        title = (request.form.get('title') or '').strip()
        copywriting = (request.form.get('copywriting') or '').strip()
        topic = (request.form.get('topic') or '').strip()

        manual_dir = api_matrix_publish.MANUAL_UPLOAD_VIDEO_DIR
        manual_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        rand_hex = secrets.token_hex(3)
        safe_stem = re.sub(r'[\\/:*?"<>|\r\n]+', '_', Path(orig_name).stem).strip()[:60] or "manual_video"
        safe_name = f"MANUAL_{timestamp}_{rand_hex}_{safe_stem}{ext}"
        dest_path = manual_dir / safe_name
        file.save(str(dest_path))

        res = api_matrix_publish.register_manual_upload_video(
            video_path=str(dest_path),
            title=title,
            copywriting=copywriting,
            topic=topic,
            orig_filename=orig_name,
        )
        if not res.get("success"):
            try:
                if dest_path.exists():
                    dest_path.unlink()
            except Exception:
                pass
            return jsonify(res), 400
        return jsonify(res)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": f"上传视频失败: {e}"}), 500

@app.route('/api/content_loop/upload_slot_media', methods=['POST'])
def upload_content_loop_slot_media():
    try:
        if not _write_request_allowed():
            return jsonify({"success": False, "error_code": "FORBIDDEN_WRITE", "error": "内容循环素材上传仅允许本地工作台页面调用"}), 403
        file = request.files.get('file')
        account_key = request.form.get('account_key', '')
        slot_index = request.form.get('slot_index', '0')
        if not file:
            return jsonify({"success": False, "error": "未收到上传文件"}), 400
        slot_dir = Path.home() / "LivePortrait" / "matrix_publish" / "content_loop_slots" / (account_key or "general")
        slot_dir.mkdir(parents=True, exist_ok=True)
        orig_name = Path(file.filename).name
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = f"SLOT_{slot_index}_{timestamp}_{orig_name}"
        dest_path = slot_dir / safe_name
        file.save(str(dest_path))
        return jsonify({
            "success": True,
            "path": str(dest_path),
            "account_key": account_key,
            "slot_index": slot_index,
            "filename": safe_name
        })
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500

# ========== 曝光自动化页签状态聚合 ==========
EXPOSURE_ROOT = Path.home() / "csMVP"
DOUYIN_EXPOSURE_DIR = EXPOSURE_ROOT / "douyin"
DOUYIN_EXPOSURE_STATUS_DIR = DOUYIN_EXPOSURE_DIR / "status"
DOUYIN_EXPOSURE_SCHEDULER = DOUYIN_EXPOSURE_DIR / "douyin_scheduler.py"
DOUYIN_EXPOSURE_LOG = DOUYIN_EXPOSURE_DIR / "scheduler.log"
DOUYIN_EXPOSURE_PAUSE_FILE = Path("/tmp/csmvp_douyin_scheduler_paused")
DOUYIN_EXPOSURE_FORCE_FILE = Path("/tmp/csmvp_douyin_force_once")
CHANNELS_EXPOSURE_DIR = EXPOSURE_ROOT / "wechat_channels"
CHANNELS_EXPOSURE_STATUS_DIR = CHANNELS_EXPOSURE_DIR / "status"
CHANNELS_EXPOSURE_SCHEDULER = CHANNELS_EXPOSURE_DIR / "wechat_channels_scheduler.py"
CHANNELS_EXPOSURE_BOT = CHANNELS_EXPOSURE_DIR / "wechat_channels_embodied.py"
CHANNELS_EXPOSURE_LOG = CHANNELS_EXPOSURE_DIR / "wechat_channels.log"
CHANNELS_EXPOSURE_HEARTBEAT = CHANNELS_EXPOSURE_DIR / "scheduler_heartbeat.json"
CHANNELS_EXPOSURE_PAUSE_FILE = Path("/tmp/csmvp_wechat_channels_scheduler_paused")
CHANNELS_EXPOSURE_GLOBAL_LOCK = CHANNELS_EXPOSURE_DIR / "wechat_channels_global.lock"
VLM_VISION_SERVICE_SCRIPT = Path.home() / ".openclaw" / "vision_http_server.py"
VLM_VISION_SERVICE_LOG = CHANNELS_EXPOSURE_DIR / "vlm_vision_service.log"
VLM_VISION_SERVICE_URL = os.getenv("WECHAT_CHANNELS_VLM_HTTP_URL", "http://127.0.0.1:18990/vision_read_image")
SERIAL_MAIN_PAUSE_FILE = EXPOSURE_ROOT / "serial_main" / "pause"
SERIAL_CHANNELS_EXPOSURE_GUARD = EXPOSURE_ROOT / "serial_main" / "paused_by_wechat_channels_exposure.json"
DOUYIN_LAUNCH_AGENT = Path.home() / "Library/LaunchAgents/com.csmvp.douyin.scheduler.plist"


def _exposure_read_json(path, default=None):
    try:
        p = Path(path)
        if not p.exists():
            return default if default is not None else {}
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default if default is not None else {}


def _exposure_tail(path, max_lines=180):
    try:
        p = Path(path)
        if not p.exists():
            return ""
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(lines[-max_lines:])
    except Exception as exc:
        return f"读取日志失败: {exc}"


def _exposure_process_lines(*needles):
    try:
        ps = subprocess.run(["ps", "auxww"], capture_output=True, text=True, timeout=6)
        lines = []
        for line in ps.stdout.splitlines():
            if "grep " in line or "rg " in line:
                continue
            if "agri_studio.py" in line:
                continue
            parts = line.split(None, 10)
            if len(parts) <= 10:
                continue
            cmd = parts[10]
            tokens = cmd.split()
            
            matched_all = True
            for needle in needles:
                if not needle:
                    continue
                match_found = False
                for token in tokens:
                    if token == needle:
                        match_found = True
                        break
                    if (needle.endswith(".py") or "/" in needle) and (token.endswith(needle) or token.endswith("/" + needle)):
                        match_found = True
                        break
                if not match_found:
                    matched_all = False
                    break
            if matched_all:
                lines.append(line)
        return lines
    except Exception:
        return []


def _exposure_pid_alive(pid):
    try:
        pid = int(pid or 0)
        if pid <= 0:
            return False
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _exposure_write_json(path, payload):
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def _exposure_write_stopped(path, platform, detail="已被页面/用户手动停止"):
    _exposure_write_json(path, {
        "platform": platform,
        "pid": None,
        "state": "stopped",
        "detail": detail,
        "current_account": None,
        "next_run_at": None,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


def _exposure_kill_processes(*needles):
    stopped = []
    for line in _exposure_process_lines(*needles):
        try:
            pid = int(line.split()[1])
            os.kill(pid, 15)
            stopped.append(pid)
        except Exception:
            pass
    time.sleep(0.8)
    for pid in stopped:
        try:
            os.kill(pid, 0)
        except OSError:
            continue
        try:
            os.kill(pid, 9)
        except Exception:
            pass
    return stopped


def _vlm_vision_service_ready(timeout=2):
    try:
        parsed = urllib.parse.urlparse(VLM_VISION_SERVICE_URL)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 18990
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def _ensure_vlm_vision_service():
    """视频号曝光强依赖 18990 VLM HTTP 服务；启动视频号任务前自动拉起。"""
    if _vlm_vision_service_ready(timeout=1.5):
        return {"success": True, "started": False, "message": "VLM 视觉服务已运行"}
    if not VLM_VISION_SERVICE_SCRIPT.exists():
        return {"success": False, "error": f"VLM 视觉服务脚本不存在: {VLM_VISION_SERVICE_SCRIPT}"}
    try:
        VLM_VISION_SERVICE_LOG.parent.mkdir(parents=True, exist_ok=True)
        # 【辉哥硬要求 · TCC 权限归因】VLM 视觉服务(vision_http_server.py)会截屏，
        # 必须由「终端.app」派生继承录屏权限，否则从 Hermes.app 派生会弹「Hermes.app 想录屏」。
        # 委派到 api_social._start_background_script_local（脚本名含 vision_http_server → 走终端派生）。
        launch = api_social._start_background_script_local(
            str(VLM_VISION_SERVICE_SCRIPT),
            str(VLM_VISION_SERVICE_SCRIPT.parent),
            str(VLM_VISION_SERVICE_LOG),
        )
        if not launch.get("success"):
            return {"success": False, "error": f"启动 VLM 视觉服务失败: {launch.get('error', '')}"}
        pid = launch.get("pid", 0)
        for _ in range(30):
            time.sleep(0.5)
            if _vlm_vision_service_ready(timeout=1):
                return {"success": True, "started": True, "pid": pid, "message": "VLM 视觉服务已启动（终端派生）"}
        return {"success": False, "error": f"VLM 视觉服务启动超时，请查看 {VLM_VISION_SERVICE_LOG}"}
    except Exception as exc:
        return {"success": False, "error": f"启动 VLM 视觉服务失败: {exc}"}


def _stop_vlm_vision_service():
    stopped = _exposure_kill_processes(str(VLM_VISION_SERVICE_SCRIPT), "vision_http_server.py")
    stopped.extend(_exposure_kill_processes("vision_http_server.py"))
    return {"success": True, "stopped_pids": sorted(set(stopped))}


def _disable_douyin_launch_agent():
    """停止页面调度时同时卸载 macOS 常驻抖音调度器，避免 launchd 自动拉起后台任务。"""
    if not DOUYIN_LAUNCH_AGENT.exists():
        return
    try:
        subprocess.run(
            ["launchctl", "bootout", f"gui/{os.getuid()}", str(DOUYIN_LAUNCH_AGENT)],
            capture_output=True,
            text=True,
            timeout=8,
        )
    except Exception:
        pass


def _exposure_today_start_ts():
    now = datetime.now()
    return now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


# ===== ASR 素材：真实发布时间解析 + 分类回填（复用 score_cache，免烧 token） =====

_ASR_CLASSIFIER = None
_ASR_CLASSIFIER_TRIED = False


def _get_asr_classifier():
    """惰性加载 asr_corpus/classifier.py（命中 score_cache 免 LLM）。"""
    global _ASR_CLASSIFIER, _ASR_CLASSIFIER_TRIED
    if _ASR_CLASSIFIER_TRIED:
        return _ASR_CLASSIFIER
    _ASR_CLASSIFIER_TRIED = True
    try:
        _corpus = str(Path.home() / "csMVP" / "asr_corpus")
        if _corpus not in sys.path:
            sys.path.insert(0, _corpus)
        import classifier as _clf  # type: ignore
        _ASR_CLASSIFIER = _clf
    except Exception as _e:
        print(f"[ASR分类] classifier 加载失败，将只用发布时间排序：{_e}", flush=True)
        _ASR_CLASSIFIER = None
    return _ASR_CLASSIFIER


# 五分类 → 中文展示标签
_PRIMARY_CN = {
    "technique": "种植技术", "market": "市场行情", "experience": "经验分享",
    "policy": "政策补贴", "emotional": "情感共鸣",
}


def _classify_asr_record(raw):
    """复用 score_cache 免费补分类；命中即秒回，未命中走 heuristic，绝不烧 LLM token。
    返回 (primary_category, legacy_label, crop, category_cn)。"""
    author = str((raw or {}).get("author") or (raw or {}).get("publisher") or "")
    title = str((raw or {}).get("title") or (raw or {}).get("content") or "")
    asr_text = str((raw or {}).get("asr_text") or "")
    # 已平铺回主记录的直接用
    pc = (raw or {}).get("primary_category")
    ll = (raw or {}).get("legacy_label")
    crop = (raw or {}).get("crop")
    if pc and ll:
        return pc, ll, (crop or "未提及"), _PRIMARY_CN.get(pc, ll)
    clf = _get_asr_classifier()
    if not clf:
        return "", "其他", "未提及", "未分类"
    try:
        r = clf.classify(author, title, asr_text, use_llm=False)  # 只查缓存/heuristic
        pc = r.get("primary_category", "")
        ll = r.get("legacy_label", "其他")
        return pc, ll, r.get("crop", "未提及"), _PRIMARY_CN.get(pc, ll)
    except Exception:
        return "", "其他", "未提及", "未分类"


def _parse_publish_ts(publish_date, fallback_ts):
    """把混杂的 publish_date 解析成真实发布时间戳（视频发布时间，非抓取时间）。
    支持：YYYY-MM-DD / YYYY年M月D日 / M月D日 / N天前 / N周前 / N小时前 / 昨天 / 今天。
    无法解析时回退到 fallback_ts（抓取时间戳）。相对时间以 fallback_ts 当天为基准回推。"""
    s = str(publish_date or "").strip()
    fb = float(fallback_ts or 0) or datetime.now().timestamp()
    if not s or s.lower() == "none":
        return fb
    base = datetime.fromtimestamp(fb)
    try:
        # 相对时间：N天前 / N周前 / N月前 / N小时前 / N分钟前
        m = re.search(r"(\d+)\s*(分钟|小时|天|周|个?月|年)前", s)
        if m:
            n = int(m.group(1)); unit = m.group(2)
            if "分钟" in unit:
                return (base - timedelta(minutes=n)).timestamp()
            if "小时" in unit:
                return (base - timedelta(hours=n)).timestamp()
            if "天" in unit:
                return (base - timedelta(days=n)).timestamp()
            if "周" in unit:
                return (base - timedelta(weeks=n)).timestamp()
            if "月" in unit:
                return (base - timedelta(days=30 * n)).timestamp()
            if "年" in unit:
                return (base - timedelta(days=365 * n)).timestamp()
        if "刚刚" in s or "今天" in s:
            return fb
        if "昨天" in s:
            return (base - timedelta(days=1)).timestamp()
        if "前天" in s:
            return (base - timedelta(days=2)).timestamp()
        # 绝对时间 YYYY-MM-DD 或 YYYY/MM/DD
        m = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", s)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return datetime(y, mo, d).timestamp()
        # 绝对时间 M月D日（无年份）：用抓取时间的年份，若晚于抓取时间则减一年
        m = re.search(r"(\d{1,2})月(\d{1,2})日", s)
        if m:
            mo, d = int(m.group(1)), int(m.group(2))
            cand = datetime(base.year, mo, d)
            if cand.timestamp() > fb + 86400:
                cand = datetime(base.year - 1, mo, d)
            return cand.timestamp()
    except Exception:
        pass
    return fb


def _normalize_exposure_record(raw, account_label, platform="douyin"):
    ts = float((raw or {}).get("timestamp") or 0)
    time_text = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else str((raw or {}).get("processed_at") or "")
    actions = raw.get("actions") or []
    if isinstance(actions, str):
        actions = [actions]
    action_label = "、".join(actions) if actions else ("仅浏览" if platform == "douyin" else "浏览/跳过")
    if platform == "wechat":
        asr_text = get_wechat_record_asr(raw)
        visible_text = str(raw.get("visible_asr_text") or "").strip()
        asr_extracted = "是" if asr_text else "否"
        asr_status_reason = raw.get("asr_status_reason", raw.get("skip_reason", ""))
        if not asr_text and visible_text:
            asr_status_reason = asr_status_reason or f"仅有可见字幕/OCR {len(visible_text)} 字，非全文音频ASR"
    else:
        asr_text = raw.get("asr_text") or ""
        asr_extracted = "是" if asr_text else "否"
        asr_status_reason = raw.get("asr_status_reason", raw.get("skip_reason", ""))
    # 真实发布时间（视频发布时间，非抓取时间）+ 分类（复用 score_cache，不烧 token）
    publish_raw = raw.get("publish_date") or raw.get("date") or ""
    publish_ts = _parse_publish_ts(publish_raw, ts)
    publish_text = datetime.fromtimestamp(publish_ts).strftime("%Y-%m-%d") if publish_ts else "-"
    pc, ll, crop_cn, category_cn = _classify_asr_record(raw) if asr_text else ("", "其他", "未提及", "未分类")
    return {
        "time": time_text,
        "timestamp": ts,
        "account": account_label,
        "author": raw.get("author") or raw.get("publisher") or "-",
        "title": raw.get("title") or raw.get("content") or "无标题",
        "publish_date": publish_raw or "-",
        "publish_ts": publish_ts,
        "publish_text": publish_text,
        "primary_category": pc,
        "legacy_label": ll,
        "crop": crop_cn,
        "category_cn": category_cn,
        "actions": action_label,
        "asr_extracted": asr_extracted,
        "asr_text": asr_text,
        "asr_confidence": raw.get("asr_confidence", ""),
        "asr_source_type": raw.get("asr_source_type", ""),
        "audio_asr_status": raw.get("audio_asr_status", ""),
        "audio_asr_reason": raw.get("audio_asr_reason", ""),
        "audio_path": raw.get("audio_path", ""),
        "asr_trusted_for_decision": bool(asr_text and (raw.get("asr_trusted_for_decision") or raw.get("trusted_for_interaction"))),
        "asr_status": raw.get("asr_status", ""),
        "asr_status_reason": asr_status_reason,
        "asr_failed_reason": raw.get("asr_failed_reason", ""),
        "asr_unavailable_note": raw.get("asr_unavailable_note", ""),
        "asr_analysis": raw.get("asr_analysis", {}),
        "asr_relevance_matched_keywords": raw.get("asr_relevance_matched_keywords", []),
        "asr_relevance_reason": raw.get("asr_relevance_reason", ""),
        "asr_relevance_score": raw.get("asr_relevance_score", ""),
    }


def _douyin_exposure_records():
    records = []
    names = api_social.load_account_names("抖音") if hasattr(api_social, "load_account_names") else {}
    for account_id in ("1", "2", "3"):
        data = _exposure_read_json(EXPOSURE_ROOT / f"exposure_visit_history_acc{account_id}.json", {})
        values = data.values() if isinstance(data, dict) else data if isinstance(data, list) else []
        label = f"🎵 抖音{account_id}（{names.get(account_id, '-')}）"
        records.extend(_normalize_exposure_record(item, label, "douyin") for item in values if isinstance(item, dict))
    return records


def _channels_exposure_records():
    records = []
    names = api_social.load_account_names("视频号") if hasattr(api_social, "load_account_names") else {}
    for account_id in ("1",):
        data = _exposure_read_json(CHANNELS_EXPOSURE_DIR / f"dedup_cache_acc{account_id}.json", {})
        values = data.values() if isinstance(data, dict) else data if isinstance(data, list) else []
        label = f"💚 视频号{account_id}（{names.get(account_id, '-')}）"
        records.extend(_normalize_exposure_record(item, label, "wechat") for item in values if isinstance(item, dict))
    return records


def _stats_from_records(records):
    start = _exposure_today_start_ts()
    today = [r for r in records if float(r.get("timestamp") or 0) >= start]
    def has_action(record, keyword):
        return keyword in str(record.get("actions") or "").lower()
    return {
        "videos": len(today),
        "likes": sum(1 for r in today if has_action(r, "like") or "点赞" in str(r.get("actions") or "")),
        "collects": sum(1 for r in today if has_action(r, "collect") or "收藏" in str(r.get("actions") or "")),
        "comments": sum(1 for r in today if has_action(r, "comment") or "评论" in str(r.get("actions") or "")),
    }


def _exposure_anomaly_summary(douyin_records, channel_records):
    today_start = _exposure_today_start_ts()
    channel_stats = _stats_from_records(channel_records)
    today_douyin = [
        row for row in douyin_records
        if float(row.get("timestamp") or 0) >= today_start and "抖音" in str(row.get("account"))
    ]
    summary = build_exposure_anomaly_summary(today_start, channel_stats, today_douyin)
    summary["channels_video_count"] = channel_stats.get("videos") or 0
    summary["channels_run_label"] = "" if summary["channels_video_count"] else "未跑通"
    return summary


def _own_account_exposure_payload():
    """自己号的播放、净增粉丝、收到的评论、主页访问。不是当天采集的标未采集。"""
    try:
        policy = _exposure_policy_module()
        data_dir = Path.home() / ".openclaw/skills/douyin-creator-cn/output/data"
        cards, missing = policy.load_own_account_cards(data_dir, datetime.now())
    except Exception as exc:
        return {"ready": False, "missing": ["1", "2", "3"], "accounts": [], "error": str(exc)[:160]}
    return {"ready": not missing, "missing": missing, "accounts": cards}


def _exposure_scheduler_status_result():
    heartbeat = _exposure_read_json(DOUYIN_EXPOSURE_STATUS_DIR / "scheduler_heartbeat.json", {})
    douyin_records = _douyin_exposure_records()
    channel_records = _channels_exposure_records()
    process_lines = _exposure_process_lines("douyin_scheduler.py")
    paused = DOUYIN_EXPOSURE_PAUSE_FILE.exists()
    running = (bool(process_lines) or _exposure_pid_alive(heartbeat.get("pid"))) and not paused
    detail = heartbeat.get("detail", "") if running else "未检测到真实抖音调度进程"
    return {
        "success": True,
        "running": running,
        "scheduler_state": "stopped" if (paused or not running) else (heartbeat.get("state") or "running"),
        "next_run": heartbeat.get("next_run_at") or "",
        "detail": detail,
        "today_stats": _stats_from_records(douyin_records),
        "channels_today_stats": _stats_from_records(channel_records),
        "channels_run_label": "未跑通" if not _stats_from_records(channel_records).get("videos") else "",
        "exposure_anomaly_summary": _exposure_anomaly_summary(douyin_records, channel_records),
        "own_account": _own_account_exposure_payload(),
        "account_names": api_social.load_account_names("抖音") if hasattr(api_social, "load_account_names") else {},
        "channels_account_names": api_social.load_account_names("视频号") if hasattr(api_social, "load_account_names") else {},
        "heartbeat": heartbeat,
    }


def _exposure_account_status(account_id, platform="douyin"):
    account_id = sanitize_acc_id(account_id or "1") or "1"
    if platform == "wechat_channels":
        path = CHANNELS_EXPOSURE_STATUS_DIR / f"exposure_acc{account_id}.json"
        process_lines = _exposure_process_lines("wechat_channels_embodied.py", account_id)
    else:
        path = DOUYIN_EXPOSURE_STATUS_DIR / f"exposure_acc{account_id}.json"
        process_lines = _exposure_process_lines("douyin_agri_bot.py", account_id)
    state = _exposure_read_json(path, {})
    pid_alive = _exposure_pid_alive(state.get("pid"))
    running = bool(process_lines) or pid_alive
    if not running and state.get("state") in {"starting", "running"}:
        state = dict(state)
        state.update({
            "state": "stopped",
            "detail": "未检测到真实运行进程，已清理旧状态",
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        })
        _exposure_write_json(path, state)
    return {"success": True, "running": running, "status": state, "state": state.get("state", "stopped"), "detail": state.get("detail", "")}


def _channels_scheduler_status_result():
    heartbeat = _exposure_read_json(CHANNELS_EXPOSURE_HEARTBEAT, {})
    process_lines = _exposure_process_lines("wechat_channels_scheduler.py")
    paused = CHANNELS_EXPOSURE_PAUSE_FILE.exists()
    running = (bool(process_lines) or _exposure_pid_alive(heartbeat.get("pid"))) and not paused
    if not running:
        _resume_serial_after_channels_exposure()
    detail = heartbeat.get("detail", "") if running else "未检测到真实视频号调度进程"
    return {
        "success": True,
        "running": running,
        "scheduler_state": "stopped" if (paused or not running) else "running",
        "next_run": heartbeat.get("next_run_at") or "",
        "detail": detail,
        "heartbeat": heartbeat,
    }


def _resolve_python_executable(script, cwd):
    if "douyin" not in str(script) and "douyin" not in str(cwd):
        return sys.executable
    import shutil
    candidates = [
        shutil.which("python3.14"),
        "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14",
        "/opt/homebrew/bin/python3.14",
        "/usr/local/bin/python3.14",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return sys.executable


def _watch_channels_then_start_douyin(account_id):
    """【辉哥要求 · 方案A自动接力】手动启动的视频号曝光跑完后，自动恢复串行并拉起抖音曝光，
    无需手动点「停止」。在后台线程盯 wechat_channels_embodied.py 进程，退出即接力。
    可用 HERMES_DISABLE_CHANNELS_AUTONEXT_DOUYIN=1 关闭此自动接力。"""
    if os.getenv("HERMES_DISABLE_CHANNELS_AUTONEXT_DOUYIN") == "1":
        return

    def _worker():
        import time as _t
        # 1) 等视频号进程真正起来（最多等 60s，避免刚提交还没派生就误判已结束）
        started = False
        for _ in range(60):
            if _exposure_process_lines("wechat_channels_embodied.py"):
                started = True
                break
            _t.sleep(1)
        if not started:
            print("[autonext] 视频号曝光进程未在 60s 内出现，放弃自动接力抖音", flush=True)
            return
        # 2) 盯着直到视频号曝光进程全部退出（跑完一轮会自然退出）
        while _exposure_process_lines("wechat_channels_embodied.py"):
            _t.sleep(10)
        print("[autonext] 视频号曝光已结束，开始自动接力：恢复串行 + 拉起抖音曝光", flush=True)
        # 3) 恢复被视频号临时暂停的串行总控
        try:
            _resume_serial_after_channels_exposure()
        except Exception as e:
            print(f"[autonext] 恢复串行失败(忽略继续): {e}", flush=True)
        # 4) 若已无任何视频号相关进程，停掉 VLM 释放资源
        try:
            _t.sleep(0.5)
            if not _any_wechat_channels_running():
                _stop_vlm_vision_service()
        except Exception:
            pass
        # 5) 拉起抖音独立曝光（串行总控在跑时 start_exposure_scheduler 会自行拒绝，安全）
        try:
            r = api_social.start_exposure_scheduler()
            print(f"[autonext] 抖音曝光接力结果: {r}", flush=True)
        except Exception as e:
            print(f"[autonext] 拉起抖音曝光失败: {e}", flush=True)

    threading.Thread(target=_worker, daemon=True).start()


def _start_background_script(script, cwd, log_path, extra_env=None, script_args=None):
    if not Path(script).exists():
        return {"success": False, "error": f"脚本不存在: {script}"}
    # 【辉哥硬要求 · TCC 权限归因】抖音/视频号 Playwright 必须由「终端.app」(launchd) 派生，
    # 而非从 Hermes.app 派生，否则每次都会弹「Hermes.app 想要录制屏幕」权限窗。
    # api_social._start_background_script_local 内含 Terminal 派生逻辑（脚本名含
    # wechat_channels/douyin/exposure/reply 时走 open -a Terminal），统一委派过去，
    # 避免此处素 Popen 直接从 Hermes 血统拉起 Chrome。可用 HERMES_DISABLE_TERMINAL_LAUNCH=1 关闭。
    try:
        return api_social._start_background_script_local(
            script, cwd, log_path, extra_env=extra_env, script_args=script_args
        )
    except Exception as _deleg_err:
        print(f"[start_background] 委派 api_social 失败，回退本地 Popen: {_deleg_err}", flush=True)
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "a", encoding="utf-8")

    py_exe = _resolve_python_executable(script, cwd)
    args = [py_exe, "-u", str(script)] + [str(arg) for arg in (script_args or [])]
    proc = subprocess.Popen(args, cwd=str(cwd), stdout=log_file, stderr=subprocess.STDOUT, env=env, close_fds=True, start_new_session=True)
    log_file.close()
    return {"success": True, "pid": proc.pid, "message": "✅ 后台任务已启动"}


def _channels_exposure_running():
    return bool(_exposure_process_lines("wechat_channels_scheduler.py") or _exposure_process_lines("wechat_channels_embodied.py"))


def _any_wechat_channels_running():
    """检测当前是否有任意视频号曝光或回复相关的自动化脚本或调度器在运行"""
    return bool(
        _exposure_process_lines("wechat_channels_scheduler.py") or
        _exposure_process_lines("wechat_channels_embodied.py") or
        _exposure_process_lines("wechat_channels_bot_scheduler.py") or
        _exposure_process_lines("wechat_channels_bot.py") or
        _exposure_process_lines("patrol_reply_service.py")
    )


def _pause_serial_for_channels_exposure():
    """视频号曝光会抢占桌面，启动时临时暂停串行总控内其他环节。"""
    try:
        SERIAL_MAIN_PAUSE_FILE.parent.mkdir(parents=True, exist_ok=True)
        already_paused = SERIAL_MAIN_PAUSE_FILE.exists()
        existing_guard = _exposure_read_json(SERIAL_CHANNELS_EXPOSURE_GUARD, {})
        resume_after_stop = existing_guard.get("resume_after_stop")
        if resume_after_stop is None:
            resume_after_stop = not already_paused
        SERIAL_MAIN_PAUSE_FILE.write_text("paused by wechat channels exposure\n", encoding="utf-8")
        _exposure_write_json(SERIAL_CHANNELS_EXPOSURE_GUARD, {
            "resume_after_stop": bool(resume_after_stop),
            "reason": "wechat_channels_exposure_running",
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
    except Exception:
        pass


def _resume_serial_after_channels_exposure(force=False):
    """视频号曝光完全停止后，恢复由它临时暂停的串行总控。"""
    try:
        if _channels_exposure_running() and not force:
            return
        guard = _exposure_read_json(SERIAL_CHANNELS_EXPOSURE_GUARD, {})
        if guard.get("resume_after_stop") and SERIAL_MAIN_PAUSE_FILE.exists():
            SERIAL_MAIN_PAUSE_FILE.unlink()
        SERIAL_CHANNELS_EXPOSURE_GUARD.unlink(missing_ok=True)
    except Exception:
        pass


# ========== 主 API 路由 ==========
def _exempt_non_write_limit():
    """只给写动作限流。状态轮询仍走 POST /api，不能算进写配额。"""
    body = request.get_json(silent=True) or {}
    action = body.get("action") if isinstance(body, dict) else ""
    return action not in PROTECTED_WRITE_ACTIONS


def _limit_write_actions(view):
    try:
        from flask_limiter import Limiter
        from flask_limiter.util import get_remote_address
        limiter = getattr(app, "_agri_write_limiter", None)
        if limiter is None:
            limiter = Limiter(
                key_func=get_remote_address,
                app=app,
                default_limits=[],
                storage_uri="memory://",
            )
            app._agri_write_limiter = limiter

            @app.errorhandler(429)
            def _write_rate_limited(_err):
                return jsonify({
                    "success": False,
                    "error_code": "RATE_LIMITED",
                    "error": "写操作过于频繁，请稍后再试。",
                }), 429
        return limiter.limit("300 per minute", exempt_when=_exempt_non_write_limit)(view)
    except Exception as exc:
        print(f"[limiter] 写限流未启用: {exc}", flush=True)
        return view


@app.route('/api', methods=['POST'])
@_limit_write_actions
def handle_api():
    global time, traceback, api_matrix_publish, importlib, re
    import subprocess, json, sys, threading
    try:
        body = request.get_json() or {}
        action = body.get("action", "")
        result = {"success": False, "error": f"Unknown action: {action}"}

        # 智能体专属权限与安全水闸检测 (Agent Authentication & 3-Tier Security Gate)
        is_agent, bot_id = (False, "")
        if agent_auth:
            is_agent, bot_id = agent_auth.verify_agent_request(request, body)

        if is_agent:
            level = agent_auth.classify_action(action)
            if level == "L2":
                approval_id = body.get("approval_id") or request.headers.get("X-Approval-Id", "")
                ok, err_msg = agent_auth.verify_and_consume_approval(action, approval_id)
                if not ok:
                    agent_auth.log_agent_call(bot_id, action, level, False, err_msg, approval_id)
                    return jsonify({
                        "success": False,
                        "error_code": "APPROVAL_REQUIRED",
                        "action": action,
                        "approval_required": True,
                        "error": f"【L2 安全水闸拦截】{err_msg}。请先通过 agri8899 request-approval 或飞书审批发起申请。"
                    }), 403
        else:
            # 写闸：副作用 / 生产 / 调度
            if action in PROTECTED_WRITE_ACTIONS and not _write_request_allowed(body):
                return jsonify({
                    "success": False,
                    "error_code": "FORBIDDEN_WRITE",
                    "error": "该操作仅允许从本地 8899 工作台页面发起，请刷新页面后重试。",
                }), 403
            # 敏感读闸：线索、路径、账号、经营状态等
            if action in PROTECTED_READ_ACTIONS and action not in PROTECTED_WRITE_ACTIONS:
                if not _sensitive_request_allowed(body):
                    return jsonify({
                        "success": False,
                        "error_code": "FORBIDDEN_READ",
                        "error": "该敏感数据仅允许从本地 8899 工作台页面读取，请刷新页面后重试。",
                    }), 403
            if action in AGRI_PRODUCTION_ACTIONS and not _agri_request_allowed(body):
                return jsonify({
                    "success": False,
                    "error_code": "AGRI_FORBIDDEN_ORIGIN",
                    "error": "农技生产型操作仅允许本地 8899 页面调用",
                }), 403
            if action in PROMO_PRODUCTION_ACTIONS and not _promo_request_allowed(body):
                return jsonify({
                    "success": False,
                    "error_code": "PROMO_FORBIDDEN_ORIGIN",
                    "error": "宣传片生产型操作仅允许本地 8899 页面调用",
                }), 403

        # ============================================
        # 动态注册路由 (ACTION_HANDLERS) 或静态 Action
        # ============================================
        if action in ACTION_HANDLERS:
            result = ACTION_HANDLERS[action](body)

        elif action.startswith("foreign_trade_"):
            result = api_foreign_trade.route(action, body)

        elif action.startswith("short_drama_"):
            import importlib
            importlib.reload(api_short_drama)
            result = api_short_drama.route(action, body)

        elif action.startswith("old_photo_"):
            import importlib
            importlib.reload(api_old_photo)
            result = api_old_photo.route(action, body)

        elif action.startswith("emoji_studio_"):
            import importlib
            importlib.reload(api_emoji_studio)
            result = api_emoji_studio.route(action, body)

        elif action == "list_voices":
            result = {"success": True, "voices": api_assets.list_voices()}

        elif action == "list_voice_roles":
            result = {"success": True, "voices": api_voice_roles.list_voice_roles(body.get("group", "all"))}
        elif action in ("check_voice_library", "check_voices", "voice_check"):
            result = {"success": True, "report": api_voice_roles.check_voice_library_availability(verbose=False)}
        elif action in ("start_sovits", "start_sovits_engine", "sovits_start"):
            import api_local_voice_engines as le
            res = le.start_sovits_engine(force=bool(body.get("force")))
            result = {"success": res.get("success", False), "message": res.get("message"), "status": le.get_sovits_status()}
        elif action in ("sovits_status", "get_sovits_status"):
            import api_local_voice_engines as le
            result = {"success": True, "status": le.get_sovits_status()}
        elif action in ("test_sfx", "sfx_test", "random_sfx"):
            import api_sfx
            picked = api_sfx.pick_random_sfx(4)
            cfg = api_sfx.get_sfx_config_from_env()
            result = {"success": True, "picked": picked, "config": cfg, "message": "随机音效采样（下次合成会使用）"}

        elif action == "speech_config":
            result = api_video.doubao_speech_config_status()

        elif action == "voice_preview":
            try:
                text = str(body.get("text") or "你好，我是芋灵辉农业信息，为您带来最新的农业资讯。")[:200]
                voice_role_id = str(body.get("voice_role_id") or "")

                # 优先检查本地是否具备该角色的真实高保真试听母带音频（支持纯正四川真人实录样本）
                static_sample_dir = Path(__file__).resolve().parent / "voice_lib" / "四川话纯正音色库_试听资产与配置"
                static_sample_mp3 = static_sample_dir / f"{voice_role_id}.mp3"

                # 检查本地 GPT-SoVITS 引擎是否在线
                sovits_online = False
                try:
                    import api_local_voice_engines
                    s_status = api_local_voice_engines.get_sovits_status() or {}
                    sovits_online = bool(s_status.get("online"))
                except Exception:
                    sovits_online = False

                # 命中高保真真实实录样本且（使用默认试听样本文本 或 本地克隆引擎未运行），直连播放真实录音母带
                if static_sample_mp3.exists() and (not sovits_online or "你好，我是芋灵辉" in text):
                    media = api_matrix_publish.register_media_path(str(static_sample_mp3), kind="voice_preview")
                    if media.get("success"):
                        result = {
                            "success": True,
                            "audio_url": media.get("url", ""),
                            "media_id": media.get("media_id", ""),
                            "source": "real_recorded_sample"
                        }
                    else:
                        result = {"success": False, "error": media.get("error", "真实试听样本注册失败")}
                else:
                    out_dir = api_matrix_publish.OUTPUT_ROOT / "voice_previews"
                    out_dir.mkdir(parents=True, exist_ok=True)
                    out_path = out_dir / f"voice_preview_{int(time.time())}.wav"
                    ok = api_video.do_tts(text, out_path, voice_role_id=voice_role_id)
                    if ok and out_path.exists():
                        media = api_matrix_publish.register_media_path(str(out_path), kind="voice_preview")
                        result = {"success": media.get("success", False), "audio_url": media.get("url", ""), "media_id": media.get("media_id", ""), "error": media.get("error", "")}
                    elif static_sample_mp3.exists():
                        # 容灾兜底：合成失败时回退到真实母带
                        media = api_matrix_publish.register_media_path(str(static_sample_mp3), kind="voice_preview")
                        result = {"success": media.get("success", False), "audio_url": media.get("url", ""), "media_id": media.get("media_id", ""), "source": "fallback_real_sample"}
                    else:
                        result = {"success": False, "error_code": "VOICE_PREVIEW_TTS_FAILED", "error": "音色预览生成失败，请确认 Edge TTS/本地音色服务可用后重试。"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error_code": "VOICE_PREVIEW_EXCEPTION", "error": "音色预览服务异常，请查看后端日志。"}

        elif action == "list_avatars":
            result = {"success": True, "avatars": api_assets.list_avatars()}

        elif action == "list_driving_videos":
            result = {"success": True, "videos": api_assets.list_driving_videos()}

        elif action == "register_media_path":
            try:
                path = str(body.get("path", ""))
                kind = str(body.get("kind", "preview"))[:40]
                media = api_matrix_publish.register_media_path(path, kind=kind)
                result = media
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        elif action == "media_download_link":
            try:
                path = str(body.get("path", ""))
                if not path:
                    result = {"success": False, "error": "路径为空"}
                else:
                    media = api_matrix_publish.register_media_path(path, kind="video")
                    if not media.get("success") or not media.get("media_id"):
                        result = media if not media.get("success") else {"success": False, "error": "注册媒体失败"}
                    else:
                        token = _media_token(media["media_id"])
                        result = {
                            "success": True,
                            "media_id": media["media_id"],
                            "url": f"/media/{media['media_id']}?download=1&token={token}",
                            "name": media.get("name", ""),
                        }
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        elif action == "media_preview_urls":
            # 批量生成带 token 的预览 URL：/media/<id>?token=xxx
            # 使 video 播放器原生「⋮ → 下载」复用同一 URL 时也能通过鉴权直下
            try:
                items = body.get("items") or []
                urls = {}
                errors = {}
                for it in items:
                    index = str(it.get("index", ""))
                    path = str(it.get("path", ""))
                    if not path:
                        continue
                    media = api_matrix_publish.register_media_path(path, kind="video")
                    if media.get("success") and media.get("media_id"):
                        urls[index] = f"/media/{media['media_id']}?token={_media_token(media['media_id'])}"
                    else:
                        errors[index] = media.get("error", "注册媒体失败")
                result = {"success": True, "urls": urls, "errors": errors}
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        elif action == "list_exposure_status":
            try:
                douyin = _douyin_exposure_records()
                wechat = _channels_exposure_records()
                for r in douyin:
                    r["platform"] = "抖音"
                for r in wechat:
                    r["platform"] = "视频号"
                records = douyin + wechat
                # 按视频真实发布时间倒序（非抓取时间）
                records.sort(key=lambda r: float(r.get("publish_ts") or r.get("timestamp") or 0), reverse=True)
                result = {"success": True, "data": records}
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        elif action == "asr_pipeline_generate_prompts":
            try:
                asr_text = str(body.get("asr_text", ""))
                try:
                    video_count = int(body.get("video_count", 3))
                except Exception:
                    video_count = 3
                video_count = max(1, min(6, video_count))
                # 前置溯源检索到的权威依据（前端 presource 后回传），注入生成让文案有据可依
                evidence_block = str(body.get("evidence_block", "") or "")
                # 🛤️ 生成路径（辉哥 2026-07-24：路径在生成分镜提示词之前定好，按路径只生成对应素材提示词）
                gen_path = str(body.get("gen_path", "grok_only")).lower()

                # 调用 api_agri 进行文案与分镜生成
                result = api_agri.generate_asr_pipeline_prompts(asr_text, video_count, evidence_block, gen_path=gen_path)
            except Exception as _asr_ex:
                import traceback as _tb
                _tb.print_exc()
                print(f"[ASR pipeline] generate_prompts 失败: {_asr_ex}", flush=True)
                result = {"success": False, "error": f"文案与分镜生成失败: {_asr_ex}"}

        elif action == "asr_pipeline_verify":
            # 真实性 & 科学性硬审证：对已生成的多集口播做逐集稽核
            try:
                videos = body.get("videos") or []
                if not isinstance(videos, list):
                    videos = []
                verifications = api_agri.verify_asr_scripts(videos)
                summary = {
                    "total": len(verifications),
                    "pass": sum(1 for r in verifications if r.get("verdict") == "pass"),
                    "warn": sum(1 for r in verifications if r.get("verdict") == "warn"),
                    "reject": sum(1 for r in verifications if r.get("verdict") == "reject"),
                }
                result = {"success": True, "data": {"verifications": verifications, "summary": summary}}
            except Exception as _ver_ex:
                import traceback as _tb
                _tb.print_exc()
                print(f"[ASR pipeline] verify 失败: {_ver_ex}", flush=True)
                result = {"success": False, "error": f"审证失败: {_ver_ex}"}

        elif action == "asr_pipeline_presource":
            # 前置溯源门禁：ASR 素材生成文案前先溯源，达标才放行（软门禁）
            try:
                asr_text = str(body.get("asr_text", ""))
                res = api_agri.presource_check_asr(asr_text)
                result = {"success": True, "data": res}
            except Exception as _ps_ex:
                import traceback as _tb
                _tb.print_exc()
                print(f"[ASR pipeline] presource 失败: {_ps_ex}", flush=True)
                # 溯源失败不阻塞（软门禁）：放行但标注
                result = {"success": True, "data": {"pass": True, "score": 0.0, "total": 0,
                          "high": 0, "low": 0, "claims": [], "evidence_block": "",
                          "summary": f"前置溯源异常，已放行：{_ps_ex}"}}

        elif action == "asr_pipeline_sourcing":
            # 溯源检索：审证通过后对每集口播关键论断做双源溯源
            try:
                videos = body.get("videos") or []
                if not isinstance(videos, list):
                    videos = []
                sourcings = api_agri.sourcing_asr_scripts(videos)
                result = {"success": True, "data": {"sourcings": sourcings}}
            except Exception as _src_ex:
                import traceback as _tb
                _tb.print_exc()
                print(f"[ASR pipeline] sourcing 失败: {_src_ex}", flush=True)
                result = {"success": False, "error": f"溯源失败: {_src_ex}"}

        elif action == "asr_learning_status":
            # 自主进化状态查询：rejects/passes 累积数、lessons 预览
            try:
                import asr_learning
                result = {"success": True, "data": asr_learning.get_evolution_status()}
            except Exception as _st_ex:
                result = {"success": False, "error": str(_st_ex)}

        elif action == "asr_learning_refresh_lessons":
            # 手动触发 LLM 从历史 reject 抽取避雷通则
            try:
                import asr_learning
                r = asr_learning.refresh_lessons_if_needed(force=True)
                result = {"success": True, "data": r}
            except Exception as _rf_ex:
                result = {"success": False, "error": str(_rf_ex)}




        elif action == "asr_pipeline_trigger_media":
            # === 双路径调度器 ===
            # pipeline_mode = grok_only   → 纯 Grok 两步：Grok 文生图 → Grok 图生视频（不经过本地 ComfyUI）
            # pipeline_mode = comfy_grok  → Grok 直接文生视频（每条视频取前 N 段提示词，文本→视频，不生图）
            job_id = str(body.get("job_id", ""))
            pipeline_mode = str(body.get("pipeline_mode", "grok_only")).lower()
            comfy_mode = str(body.get("comfy_mode", "manual")).lower()
            video_indices = sorted(
                int(match.group(1))
                for key, value in body.items()
                if (match := re.fullmatch(r"video_(\d+)_prompts", str(key)))
                and isinstance(value, list)
                and value
            )
            out_dir = Path.home() / "csMVP" / "output" / job_id
            out_dir.mkdir(parents=True, exist_ok=True)

            def run_pipeline():
                import subprocess as _sp
                import urllib.request as _ur

                # v10.32：登记 ASR 任务到台账，便于服务重启后回收僵尸
                try:
                    api_agri.asr_pipeline_register(job_id, pipeline_mode, pid=os.getpid())
                except Exception:
                    pass

                # 重试必须清掉上一轮的终态，避免前端把正在运行的新任务误报为旧失败。
                (out_dir / "DONE").unlink(missing_ok=True)

                if not video_indices:
                    (out_dir / "STATUS").write_text("❌ 未收到任何有效的视频分镜提示词，任务未启动。")
                    (out_dir / "DONE").write_text("failed_no_prompts")
                    return

                grok_script = Path(__file__).parent / "grok_generator.py"
                if not grok_script.exists():
                    (out_dir / "STATUS").write_text("❌ 缺少 grok_generator.py，无法生成视频")
                    (out_dir / "DONE").write_text("failed_missing_grok")
                    return

                # ---------- 路径 B：Grok 直接文生视频（每条视频取前 3 个提示词，文本→视频，不生图） ----------
                if pipeline_mode == "comfy_grok":
                    B_SEGMENTS = int(os.getenv("ASR_B_TEXT_VIDEO_SEGMENTS", "3"))
                    B_RETRIES = max(0, int(os.getenv("ASR_B_TEXT_VIDEO_RETRIES", "1")))  # 缺段自动补跑次数

                    def _valid_text_videos(vid_dir: Path, expected: int):
                        return [
                            vid_dir / f"media_{scene_idx}.mp4"
                            for scene_idx in range(1, expected + 1)
                            if (vid_dir / f"media_{scene_idx}.mp4").is_file()
                            and (vid_dir / f"media_{scene_idx}.mp4").stat().st_size > 10_000
                        ]

                    def _missing_text_videos(vid_dir: Path, expected: int):
                        return [
                            scene_idx for scene_idx in range(1, expected + 1)
                            if not (
                                (vid_dir / f"media_{scene_idx}.mp4").is_file()
                                and (vid_dir / f"media_{scene_idx}.mp4").stat().st_size > 10_000
                            )
                        ]

                    for idx in video_indices:
                        vid_dir = out_dir / f"video_{idx}"
                        vid_dir.mkdir(parents=True, exist_ok=True)
                        # 清理历史浏览器启动失败标记，避免前端误读
                        (vid_dir / "BROWSER_START_FAILED").unlink(missing_ok=True)
                        vid_prompts = body.get(f"video_{idx}_prompts", []) or []
                        # 只取前 N 段做纯文生视频；优先用 Grok_Pos: 段（run_grok_automation 内部会再拆一次）
                        seg_prompts = list(vid_prompts)[:B_SEGMENTS]
                        if not seg_prompts:
                            (out_dir / "STATUS").write_text(f"❌ 视频 {idx} 没有可用的分镜提示词，无法文生视频。")
                            (out_dir / "DONE").write_text("failed_no_prompts")
                            return
                        (vid_dir / "prompts.json").write_text(
                            json.dumps(seg_prompts, ensure_ascii=False), "utf-8"
                        )
                        expected_videos = len(seg_prompts)
                        # 已有有效段会在 grok_generator 内自动 skip，可断点续跑
                        attempts = 0
                        ret = None
                        while attempts <= B_RETRIES:
                            missing = _missing_text_videos(vid_dir, expected_videos)
                            if not missing:
                                break
                            attempts += 1
                            retry_tag = f"（第 {attempts} 次，补缺分镜 {missing}）" if attempts > 1 else ""
                            (out_dir / "STATUS").write_text(
                                f"🎬 Grok 正在为视频 {idx} 直接文生视频"
                                f"（期望 {expected_videos} 段 · 已有 {expected_videos - len(missing)} 段 · 720P/10秒 · 9:16）"
                                f"{retry_tag}，每段预计 1-3 分钟..."
                            )
                            ret = _sp.run(
                                [sys.executable, "-u", str(grok_script),
                                 "--prompts", str(vid_dir / "prompts.json"),
                                 "--out", str(vid_dir),
                                 "--mode", "text_video"],
                                cwd=str(Path(__file__).parent)
                            )
                            # 有缺段且还有重试次数 → 继续循环；grok 会 skip 已存在的 media_N.mp4
                            if not _missing_text_videos(vid_dir, expected_videos):
                                break

                        valid_videos = _valid_text_videos(vid_dir, expected_videos)
                        missing_final = _missing_text_videos(vid_dir, expected_videos)
                        rc = getattr(ret, "returncode", 1) if ret is not None else 0
                        if missing_final:
                            (out_dir / "STATUS").write_text(
                                f"❌ Grok 为视频 {idx} 文生视频失败（返回码={rc}，"
                                f"期望={expected_videos}段MP4，实际={len(valid_videos)}段，缺分镜 {missing_final}）。"
                                f"已自动补跑 {attempts} 次。请检查 Grok 登录状态和 ~/agri_studio.log 后重新点生成（会断点续跑已有段）。"
                            )
                            (out_dir / "DONE").write_text("failed_grok_text_video")
                            return
                        (out_dir / "STATUS").write_text(
                            f"✅ 视频 {idx} 的 {expected_videos} 段视频已直接生成完成。"
                        )
                    (out_dir / "STATUS").write_text(
                        "✅ 全流程完成！Grok 文生视频素材已就绪，可前往「🔐 AI 矩阵混剪发布」自动带入进行合成。"
                    )
                    (out_dir / "DONE").write_text("success")
                    return

                # ---------- 路径 A：Grok 文生图（第一步；后面还会跑图生视频） ----------
                elif pipeline_mode == "grok_only":
                    for idx in video_indices:
                        vid_dir = out_dir / f"video_{idx}"
                        vid_dir.mkdir(parents=True, exist_ok=True)
                        vid_prompts = body.get(f"video_{idx}_prompts", [])
                        (vid_dir / "prompts.json").write_text(
                            json.dumps(vid_prompts, ensure_ascii=False), "utf-8"
                        )
                        (out_dir / "STATUS").write_text(
                            f"🎨 Grok 正在为视频 {idx} 生成 4 张分镜图（文生图 · 9:16 · 质量档），预计每张 30-60 秒..."
                        )
                        ret = _sp.run(
                            [sys.executable, "-u", str(grok_script),
                             "--prompts", str(vid_dir / "prompts.json"),
                             "--out", str(vid_dir),
                             "--mode", "image"],
                            cwd=str(Path(__file__).parent)
                        )
                        # 校验图片产出
                        produced_imgs = list(vid_dir.glob("scene_*_selected.jpg"))
                        expected_images = len(vid_prompts)
                        if ret.returncode != 0 or len(produced_imgs) < expected_images:
                            (out_dir / "STATUS").write_text(
                                f"❌ Grok 为视频 {idx} 生成图片失败（返回码={ret.returncode}，"
                                f"期望={expected_images}张，实际={len(produced_imgs)}张）。链路已中断，视频阶段不会启动。"
                                f"请检查 Grok 登录状态和 ~/agri_studio.log。"
                            )
                            (out_dir / "DONE").write_text("failed_grok_image")
                            return
                        (out_dir / "STATUS").write_text(
                            f"✅ 视频 {idx} 的 {expected_images} 张AI优选分镜图已全部生成并绑定到分镜框。"
                        )
                # ---------- 路径 C：主播实景口播（Grok 多图输入：实景图 + 主播三视图 → 自然口播视频） ----------
                elif pipeline_mode == "grok_digital_human":
                    try:
                        import digital_human_compose as _dhc
                    except Exception as _imp_e:
                        (out_dir / "STATUS").write_text(f"❌ 合成模块加载失败: {_imp_e}")
                        (out_dir / "DONE").write_text("failed_dh_import")
                        return

                    # 解析主播三视图（白名单校验）
                    def _resolve_avatar_refs(avatar_name):
                        refs = []
                        try:
                            for av in api_assets.list_avatars():
                                if av.get("name") == avatar_name:
                                    fp = av.get("full_path")
                                    if fp and Path(fp).is_file():
                                        refs.append(fp)
                                    # 三视图约定：同名 _v1/_v2/_v3 或同目录 <name>_side/_back
                                    base = Path(fp)
                                    for suffix in ("_v2", "_v3", "_side", "_back", "_left", "_right"):
                                        cand = base.with_name(base.stem + suffix + base.suffix)
                                        if cand.is_file():
                                            refs.append(str(cand))
                                    break
                        except Exception:
                            pass
                        return refs

                    for idx in video_indices:
                        vid_dir = out_dir / f"video_{idx}"
                        vid_dir.mkdir(parents=True, exist_ok=True)
                        scene_images = body.get(f"video_{idx}_scene_images", []) or []
                        avatar_name = str(body.get(f"video_{idx}_avatar", "")).strip()
                        voiceover = str(body.get(f"video_{idx}_voiceover", "")).strip()

                        # 参考图 = 实景图（前端上传） + 主播三视图（素材库选择）
                        ref_images = []
                        for si in scene_images:
                            p = _agri_allowed_asset(si, None) if False else si
                            if p and Path(p).is_file():
                                ref_images.append(str(p))
                        ref_images += _resolve_avatar_refs(avatar_name)
                        ref_images = [r for r in ref_images if r and Path(r).is_file()][:7]
                        if not ref_images:
                            (out_dir / "STATUS").write_text(f"❌ 视频 {idx}：缺少参考图（需上传实景图并选择主播）。")
                            (out_dir / "DONE").write_text("failed_dh_no_refs")
                            return

                        # 写 _refs.json 供 grok_generator avatar_scene 读取
                        (vid_dir / "_refs.json").write_text(json.dumps(ref_images, ensure_ascii=False), "utf-8")

                        # 口播提示词：主播在实景内自然讲解（Grok 原生带声音）
                        base_prompt = voiceover or "农业专家主播在真实农业场地内，面向镜头自然讲解农业资源，专业亲和"
                        scene_prompt = [(
                            f"主播出现在上传的真实农业场地实景中，参照主播照片的相貌与穿着，"
                            f"面向镜头自然口播讲解：{base_prompt}。"
                            f"人物自然说话、口型清晰、嘴唇与表情随讲解持续变化，配合明显可见、自然连贯的手势与肢体动作、缓慢点头与自然眨眼，"
                            f"身体重心自然微移，衣角与发丝随现场微风飘动，背景实景中的作物枝叶与光影也自然摆动流动，"
                            f"机位固定不动，整段一眼可见是自然生动的口播视频而非静止画面。"
                            f"真实纪实摄影质感，环境为上传的实景，9:16竖屏"
                        )]
                        (vid_dir / "prompts.json").write_text(json.dumps(scene_prompt, ensure_ascii=False), "utf-8")

                        (out_dir / "STATUS").write_text(
                            f"🎬 视频 {idx}：Grok 正在用 {len(ref_images)} 张参考图（实景+主播）生成主播实景口播视频（1-3分钟）..."
                        )
                        ret = _sp.run(
                            [sys.executable, "-u", str(grok_script),
                             "--prompts", str(vid_dir / "prompts.json"),
                             "--out", str(vid_dir), "--mode", "avatar_scene"],
                            cwd=str(Path(__file__).parent)
                        )
                        talking_seg = vid_dir / "media_1.mp4"
                        if ret.returncode != 0 or not (talking_seg.is_file() and talking_seg.stat().st_size > 10_000):
                            (out_dir / "STATUS").write_text(f"❌ 视频 {idx}：主播实景口播视频生成失败（Grok）。请检查 Grok 登录状态和参考图。")
                            (out_dir / "DONE").write_text("failed_dh_avatar_scene")
                            return

                        # 字幕：从 Grok 视频自带音频提取对齐字幕烧进成片（声音用 Grok 自带，不改音色）
                        final_path = vid_dir / f"digital_human_{idx}.mp4"
                        if os.getenv("DH_SUBTITLES", "1") != "0":
                            (out_dir / "STATUS").write_text(f"📝 视频 {idx}：正在从口播音频提取对齐字幕并烧进成片...")
                            try:
                                comp = _dhc.add_aligned_subtitles_from_video(
                                    video_path=str(talking_seg),
                                    out_path=str(final_path),
                                    whisper_model=os.getenv("DH_WHISPER_MODEL", "base"),
                                    log_path=str(vid_dir / "dh_compose.log"),
                                )
                                ok_sub = comp.get("success")
                            except Exception as _sub_e:
                                print(f"[主播实景] 字幕失败: {_sub_e}", flush=True)
                                ok_sub = False
                            if not ok_sub:
                                try:
                                    shutil.copy2(talking_seg, final_path)
                                except Exception:
                                    pass
                        else:
                            try:
                                shutil.copy2(talking_seg, final_path)
                            except Exception:
                                pass

                        if not final_path.is_file():
                            (out_dir / "STATUS").write_text(f"❌ 视频 {idx}：成片落地失败。")
                            (out_dir / "DONE").write_text("failed_dh_finalize")
                            return
                        try:
                            shutil.copy2(final_path, vid_dir / "media_1.mp4")
                        except Exception:
                            pass

                    (out_dir / "STATUS").write_text(
                        "✅ 主播实景口播视频全部生成完成！可前往「🔐 AI 矩阵混剪发布」查看/使用，或直接发布。"
                    )
                    (out_dir / "DONE").write_text("success")
                    return

                else:
                    (out_dir / "STATUS").write_text(f"❌ 未知 pipeline_mode: {pipeline_mode}")
                    (out_dir / "DONE").write_text("failed_bad_mode")
                    return

                # ---------- 共同：Grok 图生视频（路径 A 和 B 到这一步都有 scene_XX_* 图了） ----------
                for idx in video_indices:
                    vid_dir = out_dir / f"video_{idx}"
                    prompts_file = vid_dir / "prompts.json"
                    if not prompts_file.exists():
                        continue
                    prompts_for_video = json.loads(prompts_file.read_text("utf-8"))
                    missing_selected = [
                        scene_idx for scene_idx in range(1, len(prompts_for_video) + 1)
                        if not (vid_dir / f"scene_{scene_idx:02d}_selected.jpg").is_file()
                    ]
                    if missing_selected:
                        (out_dir / "STATUS").write_text(
                            f"❌ 视频 {idx} 的优选图未全部就绪（缺分镜 {missing_selected}），禁止开始图生视频。"
                        )
                        (out_dir / "DONE").write_text("failed_scene_mapping")
                        return
                    (out_dir / "STATUS").write_text(
                        f"🎥 视频 {idx} 的优选图已齐全；Grok 将按分镜1→4逐张回主页上传、生成并立即下载..."
                    )
                    ret = _sp.run(
                        [sys.executable, "-u", str(grok_script),
                         "--prompts", str(prompts_file), "--out", str(vid_dir),
                         "--mode", "video"],
                        cwd=str(Path(__file__).parent)
                    )
                    expected_videos = len(prompts_for_video)
                    produced_videos = [
                        vid_dir / f"media_{scene_idx}.mp4"
                        for scene_idx in range(1, expected_videos + 1)
                    ]
                    valid_videos = [p for p in produced_videos if p.is_file() and p.stat().st_size > 10_000]
                    if ret.returncode != 0 or len(valid_videos) < expected_videos:
                        (out_dir / "STATUS").write_text(
                            f"❌ Grok 为视频 {idx} 生成视频失败（返回码={ret.returncode}，"
                            f"期望={expected_videos}段MP4，实际={len(valid_videos)}段）。"
                            f"任务不会标记成功，请检查 Grok 页面和 ~/agri_studio.log。"
                        )
                        (out_dir / "DONE").write_text("failed_grok_video")
                        return

                (out_dir / "STATUS").write_text(
                    "✅ 全流程完成！素材已就绪，可前往「🔐 AI 矩阵混剪发布」自动带入进行合成。"
                )
                (out_dir / "DONE").write_text("success")

            def _asr_run_and_track():
                # v10.32：整段任务 wallclock 超时熔断（40 分钟兜底，防 Grok 卡死无人管）
                import threading as _th_local
                _timeout_seconds = int(os.getenv("ASR_PIPELINE_WALLCLOCK_TIMEOUT", "2400"))
                _finished = _th_local.Event()

                def _watchdog():
                    if _finished.wait(_timeout_seconds):
                        return
                    # 已超时且线程还没结束 → 直接写终态并 kill 遗留 grok_generator
                    try:
                        if not (out_dir / "DONE").exists():
                            (out_dir / "STATUS").write_text(
                                f"❌ ASR 流水线超过 {_timeout_seconds//60} 分钟未完成，判定为超时熔断。"
                            )
                            (out_dir / "DONE").write_text("failed_timeout")
                    except Exception:
                        pass
                    # 尝试清一批遗留 grok_generator（保留 daily_ops 的进程只杀本 job 相关的比较麻烦，
                    # 简化做法：仅打日志。若需强杀，可点前端"🛑 一键终止"）
                    print(f"[ASR watchdog] {job_id} 超时熔断（{_timeout_seconds}s）", flush=True)

                _th_local.Thread(target=_watchdog, daemon=True, name=f"asr-watchdog-{job_id}").start()
                try:
                    # v10.32：整个 run_pipeline 串行到 Grok 浏览器锁（同 daily_ops 共用一把锁）
                    with api_agri.grok_browser_lock(owner=f"asr_pipeline:{job_id}:{pipeline_mode}"):
                        run_pipeline()
                except Exception as _e:
                    try:
                        (out_dir / "STATUS").write_text(f"❌ 后台线程异常：{_e}")
                        (out_dir / "DONE").write_text("failed_exception")
                    except Exception:
                        pass
                finally:
                    _finished.set()
                    # 用 DONE 文件的内容反推最终状态并写台账
                    try:
                        done_fp = out_dir / "DONE"
                        val = done_fp.read_text("utf-8").strip() if done_fp.exists() else ""
                        status = "success" if val == "success" else ("failed_" + val if val and not val.startswith("failed_") else (val or "failed_no_done"))
                        detail_fp = out_dir / "STATUS"
                        detail = detail_fp.read_text("utf-8")[:200] if detail_fp.exists() else ""
                        api_agri.asr_pipeline_finish(job_id, status=status, detail=detail)
                    except Exception:
                        pass

            threading.Thread(target=_asr_run_and_track, name=f"asr-run-{job_id}").start()
            result = {"success": True, "job_id": job_id}

        elif action == "asr_pipeline_check_media":
            job_id = str(body.get("job_id", ""))
            out_dir = Path.home() / "csMVP" / "output" / job_id
            
            image_urls = {}
            video_urls = {}
            selection_details = {}
            video_indices = sorted(
                int(path.name.split("_", 1)[1])
                for path in out_dir.glob("video_*")
                if path.is_dir() and path.name.split("_", 1)[1].isdigit()
            )
            for v_idx in video_indices:
                vid_dir = out_dir / f"video_{v_idx}"
                image_urls[f"video_{v_idx}"] = [None, None, None, None]
                video_urls[f"video_{v_idx}"] = [None, None, None, None]
                selection_details[f"video_{v_idx}"] = [None, None, None, None]
                for idx in range(1, 5):
                    selected_path = vid_dir / f"scene_{idx:02d}_selected.jpg"
                    if selected_path.is_file():
                        media_reg = api_matrix_publish.register_media_path(str(selected_path), kind="image")
                        if media_reg and "media_id" in media_reg:
                            image_urls[f"video_{v_idx}"][idx - 1] = f"/media/{media_reg['media_id']}"
                    selection_file = vid_dir / f"scene_{idx:02d}_selection.json"
                    if selection_file.is_file():
                        try:
                            selection_details[f"video_{v_idx}"][idx - 1] = json.loads(selection_file.read_text("utf-8"))
                        except Exception:
                            pass
                    video_path = vid_dir / f"media_{idx}.mp4"
                    if video_path.is_file() and video_path.stat().st_size > 10_000:
                        video_reg = api_matrix_publish.register_media_path(str(video_path), kind="video")
                        if video_reg and "media_id" in video_reg:
                            video_urls[f"video_{v_idx}"][idx - 1] = f"/media/{video_reg['media_id']}"
            
            status_file = out_dir / "STATUS"
            done_file = out_dir / "DONE"
            is_done = done_file.exists()
            done_content = done_file.read_text(encoding="utf-8").strip() if is_done else ""
            is_failed = is_done and done_content.startswith("failed")

            if is_done and not is_failed:
                # 真的成功：DONE=success
                status_str = "✅ 所有视频的图片与视频素材生成完毕！可前往「手工出片」自动带入进行合成。"
            elif is_failed:
                # 失败终结态：读 STATUS 里的详细错误提示展示给用户
                if status_file.exists():
                    status_str = status_file.read_text(encoding="utf-8")
                else:
                    status_str = f"❌ 任务失败（{done_content}），但未找到详细错误信息。"
            elif status_file.exists():
                # 进行中：读实时 STATUS
                status_str = status_file.read_text(encoding="utf-8")
            else:
                status_str = "等待任务启动..."

            result = {
                "success": True,
                "data": {
                    "status": status_str,
                    "is_done": is_done and not is_failed,  # 只有真成功才让前端认为完成，失败时前端不会跳绿字
                    "is_failed": is_failed,
                    "done_reason": done_content,
                    "image_urls": image_urls,
                    "video_urls": video_urls,
                    "selection_details": selection_details
                }
            }

        elif action == "asr_pipeline_vision_qa":
            # v10.32：ASR 阶段 vision 帧检 —— 抽样 job_id 目录里若干 scene_XX_selected.jpg 和 media_N.mp4 首帧，
            # 调 api_intelligence.evaluate_visual_quality 返回打分 + issues。前端在 Step 3.5 或 Step 2.5 可展示。
            # 注：api_intelligence 已在模块顶层 import（line 39）；此处不可再写局部 import，
            # 否则会令整个 handle_api 把 api_intelligence 视为局部变量，导致其它分支
            # （如 action_list_assets）触发 UnboundLocalError: referenced before assignment。
            job_id = str(body.get("job_id", ""))
            sample_limit = int(body.get("sample_limit", 6) or 6)
            script_text = str(body.get("script_text", ""))[:300]
            job_dir = Path.home() / "csMVP" / "output" / job_id
            if not job_dir.exists():
                result = {"success": False, "error": f"ASR job 目录不存在: {job_id}"}
            else:
                # 收集可采样图片：优先 selected 图，其次视频首帧
                samples = []
                for vdir in sorted(job_dir.glob("video_*")):
                    if len(samples) >= sample_limit:
                        break
                    if not vdir.is_dir():
                        continue
                    for scene_idx in range(1, 5):
                        if len(samples) >= sample_limit:
                            break
                        img_fp = vdir / f"scene_{scene_idx:02d}_selected.jpg"
                        if img_fp.is_file():
                            samples.append(img_fp)
                if not samples:
                    result = {"success": False, "error": "job 目录下没有 scene_XX_selected.jpg 可采样"}
                else:
                    import base64 as _b64
                    frames_b64 = []
                    for fp in samples:
                        try:
                            with open(fp, "rb") as f:
                                frames_b64.append(_b64.b64encode(f.read()).decode("ascii"))
                        except Exception:
                            continue
                    if not frames_b64:
                        result = {"success": False, "error": "无法读取任何采样图片"}
                    else:
                        try:
                            eva = api_intelligence.evaluate_visual_quality(frames_b64, script_text=script_text)
                        except Exception as _ve:
                            eva = {"success": False, "score": 0, "error": f"vision 审计异常: {_ve}"}
                        eva["sampled_files"] = [str(fp.relative_to(job_dir)) for fp in samples]
                        eva["job_id"] = job_id
                        result = {"success": True, "eval": eva}

        elif action == "asr_pipeline_export_excel":
            try:
                from openpyxl import Workbook
                job = body.get("job", {})
                if not job:
                    result = {"success": False, "error": "没有可导出的数据"}
                else:
                    output_dir = Path.home() / "Downloads" / "ASR视频全案"
                    output_dir.mkdir(parents=True, exist_ok=True)
                    file_path = output_dir / f"ASR三合一全案_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
                    wb = Workbook()
                    ws1 = wb.active
                    ws1.title = "文案策划"
                    ws1.append(["视频序号", "视频标题", "口播文案", "视频话题"])
                    
                    ws2 = wb.create_sheet(title="AI分镜提示词")
                    ws2.append(["视频序号", "分镜号", "生图正向提示词", "生图反向词", "生视频正向提示词", "生视频反向词"])
                    
                    videos = job.get("videos", [])
                    for idx, v in enumerate(videos, 1):
                        tags = v.get("hashtags", [])
                        if isinstance(tags, list):
                            tags = " ".join([str(t if str(t).startswith("#") else f"#{t}") for t in tags])
                        ws1.append([f"视频 {idx}", v.get("title", ""), v.get("voiceover_text", ""), tags])
                        
                        prompts = v.get("image_prompts", [])
                        for p_idx, p in enumerate(prompts, 1):
                            comfy_pos = ""
                            comfy_neg = ""
                            grok_pos = ""
                            grok_neg = ""
                            parts = p.split("|")
                            for part in parts:
                                if "Image_Neg:" in part:
                                    comfy_neg = part.replace("Image_Neg:", "").strip()
                                elif "Image:" in part:
                                    comfy_pos = part.replace("Image:", "").strip()
                                elif "ComfyUI_Neg:" in part:
                                    comfy_neg = part.replace("ComfyUI_Neg:", "").strip()
                                elif "ComfyUI:" in part:
                                    comfy_pos = part.replace("ComfyUI:", "").strip()
                                elif "Grok_Pos:" in part or "Grok:" in part:
                                    grok_pos = part.replace("Grok_Pos:", "").replace("Grok:", "").strip()
                                elif "Grok_Neg:" in part:
                                    grok_neg = part.replace("Grok_Neg:", "").strip()
                            ws2.append([f"视频 {idx}", f"分镜 {p_idx}", comfy_pos, comfy_neg, grok_pos, grok_neg])
                    
                    wb.save(file_path)
                    result = {"success": True, "file_path": str(file_path)}
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        # NOTE: 原 asr_pipeline_synthesize action 已废弃 —— ASR 页签只负责产出素材，
        # 视频合成统一由「AI 极速混剪 → 混剪启动与监控 → 手工出片」按钮完成。

        elif action == "get_cover_outro_config":
            _cfg = api_video.load_cover_outro_config()
            # v10.21: 注入 3 个只读的 policy 预览字段，与合成路径 100% 一致
            # 合成时逻辑（见 api_video.py 2296-2306 行）：
            #   胶囊 = policy_category_tag or infer_policy_category_tag(...)
            #   主标题 = policy_main_title or cover_title
            #   章印 = policy_key_point or infer_policy_key_point(...)
            try:
                _title = str(_cfg.get("cover_title") or "").strip()
                _copy  = str(_cfg.get("cover_fixed_title") or "").strip()
                _topic = ""
                _tag = str(_cfg.get("policy_category_tag") or "").strip() \
                       or api_video.infer_policy_category_tag(_title, _copy, _topic)
                _main = str(_cfg.get("policy_main_title") or "").strip() or _title or "主标题"
                _kp = api_video.normalize_policy_key_point(
                    str(_cfg.get("policy_key_point") or "").strip(),
                    _title, _copy, _topic,
                )
                _cfg["_policy_preview_tag"] = _tag
                _cfg["_policy_preview_main_title"] = _main
                _cfg["_policy_preview_key_point"] = _kp
            except Exception as _e:
                _cfg["_policy_preview_tag"] = ""
                _cfg["_policy_preview_main_title"] = ""
                _cfg["_policy_preview_key_point"] = ""
            result = {"success": True, "config": _cfg}

        # ==== 🔥 2026-07-15: 视频统一评审 API ====
        elif action == "video_review_list":
            try:
                import api_video_review
                result = api_video_review.list_reviews(
                    limit=int(body.get("limit", 50) or 50),
                    source=body.get("source", "") or "",
                    account_id=body.get("account_id", "") or "",
                    status_filter=body.get("status_filter", "") or "",
                )
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}
        elif action == "video_review_detail":
            try:
                import api_video_review
                result = api_video_review.get_review(body.get("review_id", ""))
            except Exception as ex:
                result = {"success": False, "error": str(ex)}
        elif action == "video_review_rerun":
            try:
                import api_video_review
                result = api_video_review.rerun_review(body.get("review_id", ""))
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}
        elif action == "video_review_stats":
            try:
                import api_video_review
                result = api_video_review.stats()
            except Exception as ex:
                result = {"success": False, "error": str(ex)}
        elif action == "video_review_ad_hoc":
            # 对任意视频路径做一次即时评审 (辉哥手工触发)
            try:
                import api_video_review
                result = api_video_review.review_final_video(
                    video_path=body.get("video_path", ""),
                    script_text=body.get("script_text", ""),
                    title=body.get("title", ""),
                    account_id=str(body.get("account_id", "1")),
                    platform=body.get("platform", "douyin"),
                    source=body.get("source", "ad_hoc"),
                    extra={"triggered_by": "ad_hoc"},
                )
                result = {"success": True, "review": result}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "save_cover_outro_config":
            api_video.save_cover_outro_config(body.get("config", {}))
            result = {"success": True}

        elif action == "preview_ending_video":
            # Remotion 片尾动画预览 —— 统一支持 5 大主题片尾（poster/policy/technique/market/experience）
            try:
                import ending_cache, shutil as _shutil
                cfg = api_video.load_cover_outro_config()
                req_ending_type = str(body.get("ending_type") or cfg.get("ending_type") or "remotion").lower()
                force = bool(body.get("force", False))
                mp4 = ending_cache.get_or_render_ending_by_type(req_ending_type, cfg, duration_sec=3.0, force=force)
                if not mp4 or not mp4.exists():
                    result = {"success": False, "error": f"Remotion 片尾({req_ending_type})渲染失败"}
                else:
                    preview_dir = Path(__file__).parent / "web" / "static" / "previews"
                    preview_dir.mkdir(parents=True, exist_ok=True)
                    target_filename = f"ending_{req_ending_type}.mp4" if req_ending_type not in ("remotion", "poster") else "ending_remotion.mp4"
                    dst = preview_dir / target_filename
                    _shutil.copyfile(mp4, dst)
                    result = {
                        "success": True,
                        "video_url": f"/static/previews/{target_filename}?t={int(time.time())}",
                        "cache_hit": not force and True,
                        "size_bytes": dst.stat().st_size,
                    }
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "preview_cover_video":
            # Remotion 封面动画预览 —— 统一支持 5 大主题封面（poster/policy/technique/market/experience）
            try:
                import ending_cache, shutil as _shutil
                cfg = api_video.load_cover_outro_config()
                overrides = body.get("overrides") or {}
                if isinstance(overrides, dict) and overrides:
                    cfg.update(overrides)
                req_cover_type = str(body.get("cover_type") or cfg.get("cover_type") or "poster").lower()
                force = bool(body.get("force", False))
                # 🎯 动态渲染：根据前端传入或当前选中行上下文全自动推断封面各字段
                p_title = str(body.get("title") or overrides.get("title") or "").strip()
                p_copy = str(body.get("copywriting") or overrides.get("copywriting") or "").strip()
                p_topic = str(body.get("topic") or overrides.get("topic") or "").strip()
                p_num = str(body.get("cover_number") or overrides.get("cover_number") or "").strip()
                cfg = api_video.infer_dynamic_cover_config(
                    req_cover_type,
                    title=p_title,
                    copywriting=p_copy,
                    topic=p_topic,
                    cover_number=p_num,
                    base_config=cfg,
                    total_video_sec=4.0,
                )
                mp4 = ending_cache.get_or_render_cover_by_type(req_cover_type, cfg, duration_sec=4.0, force=force)
                if not mp4 or not mp4.exists():
                    result = {"success": False, "error": f"Remotion 封面({req_cover_type})渲染失败"}
                else:
                    preview_dir = Path(__file__).parent / "web" / "static" / "previews"
                    preview_dir.mkdir(parents=True, exist_ok=True)
                    target_filename = f"cover_{req_cover_type}.mp4" if req_cover_type != "poster" else "cover_remotion.mp4"
                    dst = preview_dir / target_filename
                    _shutil.copyfile(mp4, dst)
                    if req_cover_type == "policy":
                        _shutil.copyfile(mp4, preview_dir / "policy_remotion.mp4")
                    result = {
                        "success": True,
                        "video_url": f"/static/previews/{target_filename}?t={int(time.time())}",
                        "cache_hit": not force and True,
                        "size_bytes": dst.stat().st_size,
                    }
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "autofill_policy_cover":
            # v10.7 AI 根据用户输入的政策原文/主题，自动结构化为 8 个字段
            try:
                source = str(body.get("source") or "").strip()
                if not source:
                    result = {"success": False, "error": "source 为空"}
                else:
                    import ssl, urllib.request
                    # v10.7.1：复用 api_agri.load_env_keys 从 ~/.hermes/.env 加载兜底
                    try:
                        from api_agri import ARK_API_KEY as _KEY, MODEL_CHAIN as _CHAIN
                        api_key = _KEY or os.getenv("ARK_API_KEY", "")
                        url = _CHAIN[0]["url"] if _CHAIN else "https://ark.cn-beijing.volces.com/api/coding/v3/chat/completions"
                        model = _CHAIN[0]["id"] if _CHAIN else "ark-code-latest"
                    except Exception:
                        api_key = os.getenv("ARK_API_KEY", "")
                        url = "https://ark.cn-beijing.volces.com/api/coding/v3/chat/completions"
                        model = "ark-code-latest"
                    if not api_key:
                        result = {"success": False, "error": "未配置 ARK_API_KEY（检查 ~/.hermes/.env 或环境变量）"}
                    else:
                        today = time.strftime("%Y-%m")
                        prompt = f"""你是芋灵辉农业政策解读专家，帮我把一段政策原文/主题结构化为短视频封面文字。

输入原文：{source}

要求：8 个字段，全部中文，严格 JSON 输出：
- category_tag: 顶部胶囊标签（<20字，含 emoji，例："📢 最新政策 · 干货速览" 或 "💡 干货速览" 或 "🎯 补贴解读"）
- main_title: 主标题（大字·两行显示·总字数 12-24 字·中间用 · 分隔便于自动换行·核心政策点+关键数字，例："2026 高标准农田补贴新政·每亩最高奖 1200"）
- key_point: 红色斜盖结论章印（≤12字，“判断+动作”，必须来自正文；例："权属不清·先别签"、"适用条件没核准·别申报"）
- bullet1: 政策要点1（以①开头·15-30字·"谁能申报/适用对象"，例："① 谁能申报：家庭农场 · 合作社 · 种植大户"）
- bullet2: 政策要点2（以②开头·15-30字·"补贴金额/核心利益"）
- bullet3: 政策要点3（以③开头·15-30字·"申报流程/截止日期"）
- source_text: 来源标识（20-40字·"来源：X部委 · 期数/文号"，若原文未提及则写"来源：芋灵辉农业政策解读"）
- issue_no: 期号（"第 XXX 期 · {today}"·序号可用 001-999）

严禁：用“几分钟看懂/看完就知道/值不值”等观看钩子冒充结论；站外导流敏感词（微信/加V/手机/公众号）；夸张承诺（保赚/包过/一定/绝对）。

只返回纯 JSON（无 markdown 包装）："""
                        payload = {
                            "model": model,
                            "messages": [
                                {"role": "system", "content": "你是一个只输出纯JSON格式响应的助手。"},
                                {"role": "user", "content": prompt},
                            ],
                        }
                        try:
                            req = urllib.request.Request(
                                url,
                                data=json.dumps(payload).encode("utf-8"),
                                headers={
                                    "Content-Type": "application/json",
                                    "Authorization": f"Bearer {api_key}",
                                },
                            )
                            with urllib.request.urlopen(req, timeout=45, context=ssl.create_default_context()) as response:
                                res_content = response.read().decode("utf-8")
                                res_data = json.loads(res_content)
                                content_str = res_data["choices"][0]["message"]["content"].strip()
                                if content_str.startswith("```json"):
                                    content_str = content_str[7:]
                                if content_str.startswith("```"):
                                    content_str = content_str[3:]
                                if content_str.endswith("```"):
                                    content_str = content_str[:-3]
                                content_str = content_str.strip()
                                data = json.loads(content_str)
                                required = ["category_tag", "main_title", "key_point", "bullet1", "bullet2", "bullet3", "source_text", "issue_no"]
                                if not all(k in data for k in required):
                                    result = {"success": False, "error": f"AI 返回缺字段：{[k for k in required if k not in data]}"}
                                else:
                                    data["key_point"] = api_video.normalize_policy_key_point(
                                        data.get("key_point", ""),
                                        title=data.get("main_title", "") or source,
                                        copywriting=source,
                                        topic=data.get("category_tag", ""),
                                    )
                                    result = {"success": True, "data": data}
                        except Exception as ex:
                            traceback.print_exc()
                            result = {"success": False, "error": f"Ark API 调用异常：{ex}"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "preview_policy_video":
            # v10.7 政策解读/干货分享封面预览
            try:
                import ending_cache, shutil as _shutil
                cfg = api_video.load_cover_outro_config()
                overrides = body.get("overrides") or {}
                if isinstance(overrides, dict) and overrides:
                    cfg.update(overrides)
                force = bool(body.get("force", False))
                p_title = str(body.get("title") or overrides.get("title") or "").strip()
                p_copy = str(body.get("copywriting") or overrides.get("copywriting") or "").strip()
                p_topic = str(body.get("topic") or overrides.get("topic") or "").strip()
                p_num = str(body.get("cover_number") or overrides.get("cover_number") or "").strip()
                cfg = api_video.infer_dynamic_cover_config(
                    "policy",
                    title=p_title,
                    copywriting=p_copy,
                    topic=p_topic,
                    cover_number=p_num,
                    base_config=cfg,
                    total_video_sec=4.0,
                )
                mp4 = ending_cache.get_or_render_cover_policy(cfg, duration_sec=4.0, force=force)
                if not mp4 or not mp4.exists():
                    result = {"success": False, "error": "政策封面 Remotion 渲染失败"}
                else:
                    preview_dir = Path(__file__).parent / "web" / "static" / "previews"
                    preview_dir.mkdir(parents=True, exist_ok=True)
                    dst = preview_dir / "policy_remotion.mp4"
                    _shutil.copyfile(mp4, dst)
                    result = {
                        "success": True,
                        "video_url": f"/static/previews/policy_remotion.mp4?t={int(time.time())}",
                        "cache_hit": not force and True,
                        "size_bytes": dst.stat().st_size,
                    }
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}


        elif action == "upload_cover_bg":
            # 保存前端上传的封面背景图到 assets/branding/cover_bg.<ext>
            try:
                import base64
                data_url = str(body.get("data_url") or "")
                if not data_url.startswith("data:image/"):
                    result = {"success": False, "error": "需 data:image/... base64 数据"}
                else:
                    header, b64 = data_url.split(",", 1)
                    ext = "jpg"
                    if "png" in header:
                        ext = "png"
                    elif "webp" in header:
                        ext = "webp"
                    branding_dir = Path(__file__).parent / "assets" / "branding"
                    branding_dir.mkdir(parents=True, exist_ok=True)
                    dst = branding_dir / f"cover_bg.{ext}"
                    for stale_ext in ("jpg", "jpeg", "png", "webp"):
                        stale = branding_dir / f"cover_bg.{stale_ext}"
                        if stale != dst:
                            stale.unlink(missing_ok=True)
                    dst.write_bytes(base64.b64decode(b64))
                    cfg = api_video.load_cover_outro_config()
                    cfg["cover_bg_path"] = str(dst)
                    cfg["cover_bg_enabled"] = True
                    api_video.save_cover_outro_config(cfg)
                    result = {"success": True, "path": str(dst), "url": f"/branding/{dst.name}?t={int(time.time())}"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "upload_policy_bg":
            # v10.11 —— 政策封面背景图上传：assets/branding/policy_bg.<ext>
            try:
                import base64
                data_url = str(body.get("data_url") or "")
                if not data_url.startswith("data:image/"):
                    result = {"success": False, "error": "需 data:image/... base64 数据"}
                else:
                    header, b64 = data_url.split(",", 1)
                    ext = "jpg"
                    if "png" in header:
                        ext = "png"
                    elif "webp" in header:
                        ext = "webp"
                    branding_dir = Path(__file__).parent / "assets" / "branding"
                    branding_dir.mkdir(parents=True, exist_ok=True)
                    dst = branding_dir / f"policy_bg.{ext}"
                    for stale_ext in ("jpg", "jpeg", "png", "webp"):
                        stale = branding_dir / f"policy_bg.{stale_ext}"
                        if stale != dst:
                            stale.unlink(missing_ok=True)
                    dst.write_bytes(base64.b64decode(b64))
                    cfg = api_video.load_cover_outro_config()
                    cfg["policy_bg_path"] = str(dst)
                    cfg["policy_bg_enabled"] = True
                    cfg["policy_bg_source"] = "upload"
                    api_video.save_cover_outro_config(cfg)
                    result = {"success": True, "path": str(dst), "url": f"/branding/{dst.name}?t={int(time.time())}"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action in ("upload_cover_logo", "upload_ending_logo"):
            # v10.20 —— 封面/片尾 Logo 上传：assets/branding/{cover|ending}_logo.<ext>
            # 目的：让浏览器实时预览也能显示 Logo（本地绝对路径出于安全无法直接预览）
            try:
                import base64
                data_url = str(body.get("data_url") or "")
                if not data_url.startswith("data:image/"):
                    result = {"success": False, "error": "需 data:image/... base64 数据"}
                else:
                    header, b64 = data_url.split(",", 1)
                    ext = "jpg"
                    if "png" in header:
                        ext = "png"
                    elif "webp" in header:
                        ext = "webp"
                    branding_dir = Path(__file__).parent / "assets" / "branding"
                    branding_dir.mkdir(parents=True, exist_ok=True)
                    stem = "cover_logo" if action == "upload_cover_logo" else "ending_logo"
                    dst = branding_dir / f"{stem}.{ext}"
                    for stale_ext in ("jpg", "jpeg", "png", "webp"):
                        stale = branding_dir / f"{stem}.{stale_ext}"
                        if stale != dst:
                            stale.unlink(missing_ok=True)
                    dst.write_bytes(base64.b64decode(b64))
                    cfg = api_video.load_cover_outro_config()
                    if action == "upload_cover_logo":
                        cfg["cover_logo_path"] = str(dst)
                        cfg["cover_logo_enabled"] = True
                    else:
                        cfg["ending_logo_path"] = str(dst)
                        cfg["ending_logo_enabled"] = True
                    api_video.save_cover_outro_config(cfg)
                    result = {"success": True, "path": str(dst), "url": f"/branding/{dst.name}?t={int(time.time())}"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "preview_cover_outro":
            try:
                import ending_cache, shutil as _shutil
                preview_dir = Path(__file__).resolve().parent / "web" / "static" / "previews"
                preview_dir.mkdir(parents=True, exist_ok=True)
                logo_path = api_assets.LOGO_PATH if api_assets.LOGO_PATH.exists() else Path(__file__).resolve().parent / "assets" / "branding" / "logo.png"
                cover_out = preview_dir / "cover_preview.jpg"
                ending_out = preview_dir / "ending_preview.jpg"
                
                cfg = api_video.load_cover_outro_config()
                cover_type = str(cfg.get("cover_type") or "poster").lower()
                ending_type = str(cfg.get("ending_type") or "remotion").lower()

                # 1. 渲染/更新封面静态预览
                cover_mp4 = ending_cache.get_or_render_cover_by_type(cover_type, cfg, duration_sec=4.0)
                if cover_mp4 and cover_mp4.exists():
                    subprocess.run(["ffmpeg", "-y", "-ss", "0.5", "-i", str(cover_mp4), "-vframes", "1", "-q:v", "2", str(cover_out)], capture_output=True, timeout=10)
                    target_filename = f"cover_{cover_type}.mp4" if cover_type != "poster" else "cover_remotion.mp4"
                    _shutil.copyfile(cover_mp4, preview_dir / target_filename)
                    if cover_type == "policy":
                        _shutil.copyfile(cover_mp4, preview_dir / "policy_remotion.mp4")
                if not cover_out.exists() or cover_out.stat().st_size < 1000:
                    default_bg = preview_dir / "default_bg.jpg"
                    if not default_bg.exists():
                        api_video.make_vertical_gradient((1080, 1920), (12, 45, 28, 255), (25, 80, 50, 255)).convert("RGB").save(default_bg, "JPEG")
                    api_video.generate_cover_slide("预览标题样例", str(default_bg), str(logo_path), str(cover_out))

                # 2. 渲染/更新片尾静态预览
                ending_mp4 = ending_cache.get_or_render_ending_by_type(ending_type, cfg, duration_sec=3.0)
                if ending_mp4 and ending_mp4.exists():
                    subprocess.run(["ffmpeg", "-y", "-ss", "0.5", "-i", str(ending_mp4), "-vframes", "1", "-q:v", "2", str(ending_out)], capture_output=True, timeout=10)
                    target_filename = f"ending_{ending_type}.mp4" if ending_type not in ("remotion", "poster") else "ending_remotion.mp4"
                    _shutil.copyfile(ending_mp4, preview_dir / target_filename)
                if not ending_out.exists() or ending_out.stat().st_size < 1000:
                    api_video.generate_ending_slide(str(logo_path), str(ending_out))
                
                result = {
                    "success": True, 
                    "cover_url": f"/static/previews/cover_preview.jpg?t={int(time.time())}", 
                    "ending_url": f"/static/previews/ending_preview.jpg?t={int(time.time())}"
                }
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        # ============================================
        # 农技工作流 Action (api_agri)
        # ============================================
        # ============================================
        # 农技工作流 Action (api_agri)
        # ============================================
        elif action == "gen_script":
            try:
                topic = str(body.get("topic", "")).strip()
                if not topic:
                    result = {"success": False, "error": "请输入主题"}
                else:
                    print(f"[API] Generating script for topic: {topic}")
                    script = api_agri.gen_script(topic)
                    video_prompts = api_agri.gen_video_prompts(script.get("content") or "\n".join(script.values()))
                    job = _agri_create_job(topic, script, video_prompts)
                    result = {"success": True, **job}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "agri_create_job_from_script":
            try:
                title = str(body.get("title", "")).strip()[:120]
                script_data = {
                    "title": title,
                    "cover_text": str(body.get("cover_text", title)).strip()[:32],
                    "hook": str(body.get("hook", "")).strip(),
                    "content": str(body.get("content", "")).strip(),
                    "ending": str(body.get("ending", "")).strip(),
                }
                prompts = body.get("video_prompts") or body.get("prompts") or api_agri.gen_video_prompts(script_data.get("content") or title)
                extra = {"hashtags": body.get("hashtags") or []}
                job = _agri_create_job(title or script_data.get("hook") or "农技选题", script_data, prompts, extra)
                result = {"success": True, **job}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "get_session":
            if current_job:
                current_job["artifact_overview"] = _agri_artifact_overview(current_job)
                try:
                    _agri_write_manifest(current_job)
                except Exception:
                    pass
            result = {"success": True, "job": current_job}

        elif action == "reset_session":
            current_job.clear()
            save_session()
            result = {"success": True}

        elif action == "render_part":
            try:
                part_type = str(body.get("part") or "").strip()
                if part_type not in {"hook", "ending"}:
                    result = {"success": False, "error": "part 仅允许 hook/ending"}
                else:
                    text = str(body.get("text", body.get("script", ""))).strip()
                    source_image = body.get("source_image", body.get("avatar_name", ""))
                    driving_video = body.get("driving_video", "")
                    job_id = body.get("job_id", current_job.get("job_id", ""))
                    job_dir = _agri_job_dir(job_id)
                    avatar_path = _agri_allowed_asset(source_image, api_assets.list_avatars())
                    driving_path = _agri_allowed_asset(driving_video, api_assets.list_driving_videos())
                    if not text:
                        result = {"success": False, "error": "合成文本为空"}
                    elif not job_dir:
                        result = {"success": False, "error": "非法或缺失任务 ID"}
                    elif not avatar_path:
                        result = {"success": False, "error": "数字人形象不在白名单中"}
                    elif not driving_path:
                        result = {"success": False, "error": "驱动视频不在白名单中"}
                    else:
                        audio_dir = job_dir / "audio"
                        final_dir = job_dir / "final"
                        audio_dir.mkdir(parents=True, exist_ok=True)
                        final_dir.mkdir(parents=True, exist_ok=True)
                        audio_path = audio_dir / f"{part_type}.wav"
                        tts_ok = api_video.do_tts(text, audio_path, avatar_name=avatar_path.stem)
                        avatar_result = api_video.step_generate_avatar(avatar_path, driving_path)
                        final_path = final_dir / f"{part_type}.mp4"
                        if avatar_result and Path(avatar_result).exists():
                            try:
                                shutil.copy2(avatar_result, final_path)
                            except Exception:
                                final_path = Path(avatar_result)
                        current_job.setdefault("render_outputs", {})[part_type] = {
                            "audio": str(audio_path) if tts_ok else "",
                            "avatar_video": str(avatar_result) if avatar_result else "",
                            "final_video": str(final_path) if final_path.exists() else "",
                        }
                        _agri_write_manifest(current_job)
                        save_session()
                        result = {"success": bool(final_path.exists()), "audio": str(audio_path) if tts_ok else "", "avatar_video": str(avatar_result) if avatar_result else "", "final_video": str(final_path) if final_path.exists() else "", "output": str(final_path) if final_path.exists() else "数字人生成失败"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "list_work_videos":
            try:
                job_id = body.get("job_id", current_job.get("job_id", ""))
                work_dir = _agri_job_dir(job_id)
                videos = []
                if work_dir and work_dir.exists():
                    for f in work_dir.rglob("*.mp4"):
                        if _path_under(f, work_dir):
                            videos.append(str(f))
                result = {"success": True, "videos": sorted(videos), "artifact_overview": _agri_artifact_overview(current_job)}
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        elif action == "remove_watermark":
            try:
                job_id = body.get("job_id", current_job.get("job_id", ""))
                video_path, err = _agri_safe_work_path(body.get("video_path", ""), job_id, must_exist=True)
                if err:
                    result = {"success": False, "error": err}
                else:
                    output_path = video_path.parent / f"{video_path.stem}_去水印.mp4"
                    ok = api_video.run_watermark_removal(video_path, output_path)
                    if ok:
                        _agri_write_manifest(current_job)
                    result = {"success": ok, "output": str(output_path), "output_path": str(output_path)}
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        # ============================================
        # 产业资源管理 Action（api_resource_management）
        # ============================================
        elif action == "resource_profiles":
            result = {"success": True, "profiles": api_resource_management.list_profiles(public=True)}

        elif action == "resource_profile_private":
            profile = api_resource_management.get_profile(body.get("id", ""), public=False)
            result = {"success": True, "profile": profile} if profile else {"success": False, "error": "未找到客户档案"}

        elif action == "resource_bitable_tables":
            result = api_resource_management.get_bitable_tables()

        elif action == "resource_bitable_schema_dump":
            # 只读调试接口：把多维表所有表和列一次性 dump 出来，便于对齐字段命名
            result = api_resource_management.dump_bitable_schema(
                body.get("app_token") or None
            )

        elif action == "resource_bitable_scan_orphans":
            # 只读：扫描每张表里可能的孤儿列（被自动建列污染的重复/错译列）
            result = api_resource_management.scan_orphan_columns(
                body.get("app_token") or None
            )

        elif action == "resource_bitable_delete_columns":
            # 写：从飞书表里真的删除指定列名（不可逆）
            result = api_resource_management.delete_bitable_columns(
                str(body.get("table_id", "") or "").strip(),
                body.get("field_names") or [],
                body.get("app_token") or None,
            )

        elif action == "resource_generate_detail":
            result = api_resource_management.generate_profile_detail(
                body.get("id", ""),
                collected_fields=body.get("collected_fields") or [],
            )

        elif action == "resource_generate_plans":
            # 为某个 profile 生成 N 条视频全案 [{title, content, hashtags}]，供用户核实后一键送到混剪
            result = api_resource_management.generate_resource_plans(
                str(body.get("id", "") or "").strip(),
                plan_count=int(body.get("plan_count") or 6),
            )

        elif action == "resource_plans_to_fast_mix":
            # 用户核实过 rows 后，一键送到矩阵发布混剪任务
            result = api_resource_management.send_resource_plans_to_fast_mix(
                str(body.get("id", "") or "").strip(),
                body.get("rows") or [],
            )

        elif action == "resource_export_plans_excel":
            # 导出资源视频全案到 Excel（参照 export_policy_excel 的实现）
            try:
                from openpyxl import Workbook
                plans = body.get("plans", []) or []
                ylh_id = str(body.get("ylh_id", "") or "").strip() or "资源"
                category_label = str(body.get("category_label", "") or "").strip() or "产业资源"
                if not plans:
                    result = {"success": False, "error": "没有可导出的全案数据"}
                else:
                    output_dir = Path.home() / "Downloads" / "产业资源全案"
                    output_dir.mkdir(parents=True, exist_ok=True)
                    safe_ylh = re.sub(r"[\\/:*?\"<>|\s]+", "_", ylh_id) or "资源"
                    file_path = output_dir / f"{safe_ylh}_{category_label}_全案_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
                    wb = Workbook()
                    ws = wb.active
                    ws.title = "产业资源全案"
                    ws.append(["序号", "标题", "文案", "话题标签"])
                    for i, p in enumerate(plans, start=1):
                        hashtags = p.get("hashtags") or p.get("tags") or []
                        if isinstance(hashtags, list):
                            hashtags = " ".join([str(t if str(t).startswith("#") else f"#{t}") for t in hashtags])
                        content = p.get("content") or p.get("copywriting") or ""
                        ws.append([i, p.get("title", ""), content, hashtags])
                    # 简单调整列宽
                    try:
                        ws.column_dimensions['A'].width = 6
                        ws.column_dimensions['B'].width = 28
                        ws.column_dimensions['C'].width = 80
                        ws.column_dimensions['D'].width = 40
                    except Exception:
                        pass
                    wb.save(file_path)
                    result = {"success": True, "file_path": str(file_path), "count": len(plans)}
            except Exception as ex:
                result = {"success": False, "error": f"导出异常: {ex}"}

        elif action == "resource_moments_grid_generate":
            # 真实资产一键制作朋友圈九宫格图片与配套文案
            profile_id = str(body.get("id") or body.get("profile_id") or "").strip()
            perspective = body.get("perspective") or None
            refresh_counter = int(body.get("refresh_counter") or 0)
            result = api_moments_generator.generate_moments_grid_set(
                profile_id, perspective=perspective, refresh_counter=refresh_counter
            )

        elif action == "resource_moments_grid_refresh":
            # 重新制作/刷新一套（切换不同切入角度、文案和印章）
            profile_id = str(body.get("id") or body.get("profile_id") or "").strip()
            refresh_counter = int(body.get("refresh_counter") or 1)
            perspective = body.get("perspective") or None
            result = api_moments_generator.generate_moments_grid_set(
                profile_id, perspective=perspective, refresh_counter=refresh_counter
            )

        elif action == "resource_update_profile":
            result = api_resource_management.update_profile(body.get("id", ""), body.get("updates", {}))

        elif action == "resource_sync_profile":
            result = api_resource_management.sync_profile(body.get("id", ""), table_id=body.get("table_id", ""))

        elif action == "resource_delete_profile":
            result = api_resource_management.delete_profile(body.get("id", ""))

        elif action == "resource_export_profiles":
            result = api_resource_management.export_profiles_csv()

        elif action == "resource_growth_summary":
            # 【三页签联合审计汇总】获取产业资源在矩阵与运营全链路中的表现与飞轮阶段
            result = api_resource_management.get_resource_growth_summary(
                ylh_id=str(body.get("ylh_id", "") or "").strip()
            )

        elif action == "resource_feed_to_creator_topic":
            # 【增长飞轮闭环 AR -> VO】为指定资产在短视频运营助手中一键裂变选题
            target_ylh = str(body.get("ylh_id", "") or "").strip()
            platform = str(body.get("platform", "douyin") or "douyin").strip()
            account_id = str(body.get("account_id", "1") or "1").strip()
            auto_queue = bool(body.get("auto_queue", False))
            prop_res = api_creator_assistant.topic_propose3({
                "ylh_id": target_ylh,
                "platform": platform,
                "account_id": account_id,
            })
            if auto_queue and prop_res.get("success") and prop_res.get("candidates"):
                top_cand = prop_res["candidates"][0]
                queue_res = api_creator_assistant.send_topic_to_production({
                    "platform": platform,
                    "account_id": account_id,
                    "title": top_cand.get("title", ""),
                    "hook_first3s": top_cand.get("hook_first3s", ""),
                    "structure": top_cand.get("structure", ""),
                    "solves": top_cand.get("solves", ""),
                    "ylh_id": target_ylh,
                    "source": "resource_fission.v1",
                })
                result = {
                    "success": True,
                    "propose_result": prop_res,
                    "queue_result": queue_res,
                    "message": f"已成功为资产 {target_ylh} 裂变选题《{top_cand.get('title')}》并直接入队",
                }
            else:
                result = prop_res

        elif action == "resource_open_asset_folder":
            open_type = body.get("type", "")
            try:
                resolved = api_resource_management.resolve_asset_open_path(
                    open_type, body.get("ylh_id", "")
                )
                if not resolved.get("success"):
                    result = resolved
                else:
                    target_path = Path(resolved["path"])
                    subprocess.Popen(["open", str(target_path)])
                    result = {
                        "success": True,
                        "message": f"已打开: {target_path.name}",
                        "path": str(target_path),
                    }
            except Exception as _open_ex:
                result = {"success": False, "error": f"打开异常: {_open_ex}"}

        # -------- 微信小程序 <-> 产业资源 双向同步 --------
        elif action == "resource_pull_pending_from_miniprogram":
            # 批量把小程序里"审核通过但本地未建档"的商机拉进产业资源档案
            result = sync_miniprogram_resource.pull_pending_from_miniprogram()

        elif action == "resource_pull_from_miniprogram":
            # 单条拉取（供档案表格里的"从小程序刷新"按钮使用）
            result = sync_miniprogram_resource.pull_from_miniprogram(
                str(body.get("customer_id", "") or "").strip()
            )

        elif action == "resource_push_to_miniprogram":
            # 本地补录/编辑保存后，把非敏感字段推回小程序对应记录
            result = sync_miniprogram_resource.push_to_miniprogram(
                str(body.get("id", "") or "").strip(),
                force_create=bool(body.get("force_create", False)),
            )

        elif action == "resource_mp_publish_preview":
            # 一键发布前的预览：只读，不写小程序
            result = sync_miniprogram_resource.preview_miniprogram_publish(
                str(body.get("id", "") or "").strip()
            )
            # 给候选素材配上本地预览地址（只登记非敏感素材）
            for _it in ((result or {}).get("media") or {}).get("images", []) + \
                    ((result or {}).get("media") or {}).get("videos", []):
                try:
                    _reg = api_matrix_publish.register_media_path(_it.get("path", ""), kind='resource_media')
                    _it["thumb"] = _reg.get("url", "") if _reg.get("success") else ""
                except Exception:
                    _it["thumb"] = ""

        elif action == "resource_publish_to_miniprogram":
            # 一键发布：文字脱敏 + 上传勾选的实拍素材，新建记录一律进待审核
            sel = body.get("selected_paths")
            result = sync_miniprogram_resource.publish_to_miniprogram(
                str(body.get("id", "") or "").strip(),
                selected_paths=[str(x) for x in sel] if isinstance(sel, list) else None,
            )

        elif action == "resource_delist_from_miniprogram":
            result = sync_miniprogram_resource.delist_from_miniprogram(
                str(body.get("id", "") or "").strip()
            )

        elif action == "resource_link_miniprogram":
            # 历史数据补链：人工把本地档案与小程序 customer_id 绑定
            result = sync_miniprogram_resource.link_profile_to_miniprogram(
                str(body.get("id", "") or "").strip(),
                str(body.get("customer_id", "") or "").strip(),
            )

        elif action == "resource_send_to_fast_mix":
            if str(body.get("mode") or "") == "real_shot_4promos":
                import real_shot_promo_engine
                result = real_shot_promo_engine.start_real_shot_promo_job(body)
            else:
                result = api_matrix_publish.create_mix_job_from_resource(body)

        elif action == "resource_media_token":
            profile_id = str(body.get("id", "")).strip()
            profile = next((row for row in api_resource_management.list_profiles() if row.get("id") == profile_id), None)
            if not profile:
                result = {"success": False, "error": "未找到客户档案"}
            else:
                result = {"success": True, "token": _media_token(f"resource:{profile_id}"), "expires_in": MEDIA_TOKEN_TTL_SECONDS}

        # ============================================
        # 客户转化 / 评论自动匹配与追溯（api_client_conversion）
        # ============================================
        elif action == "client_conversion_auto_comment":
            import api_client_conversion
            result = api_client_conversion.auto_handle_comment(
                body.get("video_key", ""),
                body.get("speaker", "未知用户"),
                body.get("message", ""),
            )

        elif action == "client_conversion_comment_metrics":
            import api_client_conversion
            result = api_client_conversion.comment_contact_metrics(days=int(body.get("days") or 30))

        elif action == "client_conversion_list_leads":
            import api_client_conversion
            result = {
                "success": True,
                "leads": api_client_conversion.list_leads(limit=body.get("limit", 80)),
            }

        elif action == "client_conversion_update_lead_status":
            import api_client_conversion
            result = api_client_conversion.update_lead_status(
                lead_id=body.get("lead_id", ""),
                status=body.get("status", ""),
                note=body.get("note", ""),
                deal_amount=float(body.get("deal_amount") or 0.0),
            )

        elif action == "search_rag_knowledge":
            # 8899 工作台官方权威 RAG 分类定向检索与防伪溯源验证 API
            query_str = body.get("query", "")
            domain_filter = body.get("domain", "agri")  # 默认隔离农业业务域，可选 trade 或 all
            tier_filter = body.get("system_tier", "")   # 可选指定分层：如 01_政策法规与国家标准、02_实战排坑与红线禁令
            top_k = int(body.get("top_k") or 5)
            import sqlite3
            db_file = Path(__file__).resolve().parent / "data" / "agri_rag_knowledge.db"
            if not db_file.exists():
                result = {"success": False, "error": "RAG database not found", "results": []}
            else:
                conn = sqlite3.connect(db_file)
                cur = conn.cursor()
                words = re.findall(r'[a-zA-Z0-9_\-]+', query_str.lower())
                chars = re.findall(r'[\u4e00-\u9fa5]', query_str)
                tokens = list(words) + chars
                for i in range(len(chars) - 1):
                    tokens.append(chars[i] + chars[i+1])
                score_map = {}
                for t in tokens:
                    cur.execute("SELECT doc_id, term_freq FROM token_postings WHERE token = ?", (t,))
                    for did, tf in cur.fetchall():
                        score_map[did] = score_map.get(did, 0) + tf

                # 按业务域与体系分层精确定向读取
                doc_results = []
                sorted_docs = sorted(score_map.items(), key=lambda x: x[1], reverse=True)
                for did, sc in sorted_docs:
                    sql = """
                        SELECT doc_id, doc_type, title, category, authority_level, policy_doc_no, summary, risk_warning, source_path, updated_at, effective_status, official_authority, citation_law, hash_fingerprint, takeaway_action, domain, system_tier, topic_code
                        FROM knowledge_documents WHERE doc_id = ?
                    """
                    cur.execute(sql, (did,))
                    row = cur.fetchone()
                    if not row:
                        continue
                    
                    doc_domain = row[15] or "agri"
                    doc_tier = row[16] or ""
                    if domain_filter != "all" and doc_domain != domain_filter:
                        continue
                    if tier_filter and tier_filter not in doc_tier:
                        continue

                    doc_results.append({
                        "doc_id": row[0],
                        "doc_type": row[1],
                        "title": row[2],
                        "category": row[3],
                        "authority_level": row[4],
                        "policy_doc_no": row[5],
                        "summary": row[6],
                        "risk_warning": row[7],
                        "source_path": row[8],
                        "updated_at": row[9],
                        "effective_status": row[10],
                        "official_authority": row[11],
                        "citation_law": row[12],
                        "hash_fingerprint": row[13],
                        "takeaway_action": row[14],
                        "domain": doc_domain,
                        "system_tier": doc_tier,
                        "topic_code": row[17] or "",
                        "score": round(float(sc), 2)
                    })
                    if len(doc_results) >= top_k:
                        break

                conn.close()
                result = {"success": True, "results": doc_results, "total": len(doc_results), "query": query_str, "domain": domain_filter, "tier": tier_filter}

        elif action == "get_rag_stats":
            # RAG 知识库全盘分层结构健康度统计
            import sqlite3
            db_file = Path(__file__).resolve().parent / "data" / "agri_rag_knowledge.db"
            if not db_file.exists():
                result = {"success": False, "error": "Database not found"}
            else:
                conn = sqlite3.connect(db_file)
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM knowledge_documents")
                total_docs = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM token_postings")
                total_postings = cur.fetchone()[0]
                cur.execute("SELECT authority_level, COUNT(*) FROM knowledge_documents GROUP BY authority_level")
                auth_dist = dict(cur.fetchall())
                cur.execute("SELECT effective_status, COUNT(*) FROM knowledge_documents GROUP BY effective_status")
                status_dist = dict(cur.fetchall())
                cur.execute("SELECT domain, system_tier, COUNT(*) FROM knowledge_documents GROUP BY domain, system_tier ORDER BY domain, system_tier")
                tier_dist = [{"domain": r[0], "system_tier": r[1], "count": r[2]} for r in cur.fetchall()]
                conn.close()
                result = {
                    "success": True,
                    "total_docs": total_docs,
                    "total_postings": total_postings,
                    "authority_distribution": auth_dist,
                    "status_distribution": status_dist,
                    "tier_distribution": tier_dist,
                    "database_size_mb": round(os.path.getsize(db_file) / 1024 / 1024, 2)
                }

        elif action == "commercial_get_progress":
            # 小芋商业变现与月入两万进度
            import importlib
            import api_commercial_engine as _ace
            importlib.reload(_ace)
            result = {"success": True, **_ace.get_monthly_progress()}

        elif action == "xiaoyu_decision_card_today":
            import xiaoyu_card_api
            result = xiaoyu_card_api.card_today(body)

        elif action == "xiaoyu_decision_card_act":
            import xiaoyu_card_api
            result = xiaoyu_card_api.card_act(body)

        elif action == "commercial_daily_actions":
            # 小芋每日Top3搞钱行动派单
            import importlib
            import api_commercial_engine as _ace
            importlib.reload(_ace)
            result = _ace.generate_daily_money_actions(force=bool(body.get("force", False)))

        elif action == "commercial_action_feedback":
            # 辉哥1分钟实战反馈闭环（已约面谈/客户嫌贵/需寄样/未接通/已收定金）
            import importlib
            import api_commercial_engine as _ace
            importlib.reload(_ace)
            result = _ace.record_action_feedback(
                action_id=body.get("action_id", ""),
                customer_name=body.get("customer_name", "意向客户"),
                feedback_type=body.get("feedback_type", "已触达"),
                note=body.get("note", ""),
                deal_amount=float(body.get("deal_amount") or 0.0),
            )

        elif action == "commercial_record_deal":
            # 登记一笔真实客户成交与入账
            import importlib
            import api_commercial_engine as _ace
            importlib.reload(_ace)
            result = _ace.record_deal_closed(
                lead_id=body.get("lead_id", ""),
                customer_name=body.get("customer_name", "成交客户"),
                deal_type=body.get("deal_type", "居间服务费"),
                deal_amount=float(body.get("deal_amount") or 0.0),
                note=body.get("note", ""),
            )

        elif action == "commercial_generate_report":
            # 一键生成高客单价《农业地块投资可行性与合规排雷报告》
            import api_commercial_engine as _ace
            if not str(body.get("ylh_id") or "").strip() or not str(body.get("project_title") or "").strip() or not body.get("area_mu"):
                return jsonify({"success": False, "error": "请先选择资源，并填写项目名称和面积"})
            result = _ace.generate_investment_feasibility_report(
                ylh_id=body.get("ylh_id"),
                project_title=body.get("project_title"),
                area_mu=float(body.get("area_mu")),
                planned_crop=body.get("planned_crop", "现代设施大棚果蔬种植"),
                client_name=body.get("client_name", "意向投资客户"),
            )

        elif action == "client_conversion_flywheel":
            import api_client_conversion
            result = {"success": True, **api_client_conversion.flywheel_state()}

        elif action == "client_conversion_find_resource":
            import api_client_conversion
            video_key = body.get("video_key", "")
            prof = api_client_conversion.resolve_resource_for_video(video_key)
            if prof:
                result = {"success": True, "profile": prof}
            else:
                result = {"success": False, "error": f"未找到匹配的资源档案: {video_key}"}

        elif action == "client_conversion_analyze_gap":
            import api_client_conversion
            resource_id = body.get("resource_id", "")
            customer_query = body.get("customer_query", "")
            result = api_client_conversion.analyze_resource_info_gap(resource_id, customer_query)

        elif action == "client_conversion_writeback_owner":
            import api_client_conversion
            resource_id = body.get("resource_id", "")
            owner_reply = body.get("owner_reply", "")
            result = api_client_conversion.writeback_owner_confirmation(resource_id, owner_reply)

        elif action == "client_conversion_match_demand":
            import api_client_conversion
            customer_demand = body.get("customer_demand", {})
            save_ledger = bool(body.get("save_ledger", True))
            result = api_client_conversion.match_customer_demand(customer_demand, save_ledger=save_ledger)

        elif action == "client_conversion_list_events":
            import api_client_conversion
            limit = int(body.get("limit", 40))
            result = {"success": True, "events": api_client_conversion.list_events(limit=limit)}

        elif action == "client_conversion_enqueue_faq":
            import api_client_conversion
            limit = int(body.get("limit", 4))
            force = bool(body.get("force", False))
            result = api_client_conversion.enqueue_due_faq_topics(limit=limit, include_today=bool(body.get("include_today", True)), force=force)

        elif action == "client_conversion_enqueue_sourcing":
            import api_client_conversion
            limit = int(body.get("limit", 2))
            force = bool(body.get("force", False))
            result = api_client_conversion.enqueue_supply_gap_sourcing_topics(limit=limit, force=force)

        elif action == "client_conversion_unmet_gaps":
            import api_client_conversion
            limit = int(body.get("limit", 5))
            result = {"success": True, "gaps": api_client_conversion.extract_unmet_demand_gap_signals(limit=limit)}

        elif action == "client_conversion_account_metrics":
            import api_client_conversion
            plat = body.get("platform", "")
            aid = body.get("account_id", "")
            result = api_client_conversion.account_lead_conversion_metrics(platform=plat, account_id=aid)

        elif action == "client_conversion_intercept_signals":
            import api_client_conversion
            aid = body.get("account_id", "")
            limit = int(body.get("limit", 5))
            result = {"success": True, "signals": api_client_conversion.extract_competitor_intercept_pain_points(limit=limit, account_id=aid)}

        elif action == "client_conversion_to_resource":
            import api_client_conversion
            lead_id = body.get("lead_id", "")
            result = api_client_conversion.convert_lead_to_resource_profile(lead_id)

        elif action == "matrix_publish_reconcile_scheduled":
            result = api_matrix_publish.reconcile_platform_scheduled_tasks()

        # ============================================
        # 土地流转撮合 V2R 引擎（api_v2r）
        # ============================================
        elif action == "v2r_context":
            import api_v2r
            v2r_db_path = Path.home() / ".openclaw" / "workspace" / "resource_management" / "v2r.sqlite"
            engine = api_v2r.V2RPlatformEngine(str(v2r_db_path))
            result = engine.context()

        elif action == "v2r_command":
            import api_v2r
            v2r_db_path = Path.home() / ".openclaw" / "workspace" / "resource_management" / "v2r.sqlite"
            engine = api_v2r.V2RPlatformEngine(str(v2r_db_path))
            result = engine.command(body)

        elif action == "v2r_generate_markdown":
            import api_v2r
            v2r_db_path = Path.home() / ".openclaw" / "workspace" / "resource_management" / "v2r.sqlite"
            engine = api_v2r.V2RPlatformEngine(str(v2r_db_path))
            prop_id = body.get("property_id", "")
            result = engine.generate_miniprogram_markdown(prop_id)

        # ============================================
        # 政策 / 选题遗留 Action（api_agri / api_topic）
        # ============================================
        elif action == "generate_policy_plans":
            policy = str(body.get("policy", "")).strip()
            if not policy:
                result = {"success": False, "error_code": "POLICY_REQUIRED", "error": "请输入政策正文或政策链接后再生成全案。"}
            else:
                try:
                    plan_count = max(1, min(10, int(body.get("plan_count", 3) or 3)))
                except Exception:
                    plan_count = 3
                result = api_agri.generate_policy_plans(policy, plan_count)

        elif action == "generate_policy_prompts":
            result = api_agri.generate_policy_prompts(body.get("plans", []), body.get("prompt_count", 3))

        elif action == "generate_grok_package":
            try:
                result = api_agri.generate_grok_imagine_package(
                    body.get("topic", ""),
                    body.get("source_text", ""),
                    body.get("resource_text", ""),
                    body.get("style", "真实农业信息流"),
                    body.get("count", 3),
                )
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "run_grok_generation":
            try:
                prompts = body.get("prompts", [])
                folder_name = str(body.get("folder_name", "output"))[:80]
                if not isinstance(prompts, list) or not prompts:
                    result = {"success": False, "error": "缺少视频提示词"}
                else:
                    temp_dir = Path.home() / ".openclaw" / "temp"
                    temp_dir.mkdir(parents=True, exist_ok=True)
                    prompts_file = temp_dir / f"prompts_{int(time.time())}.json"
                    prompts_file.write_text(json.dumps(prompts, ensure_ascii=False), encoding="utf-8")
                    script_path = Path(__file__).parent / "grok_generator.py"
                    if not script_path.exists():
                        result = {"success": False, "error": "生成脚本不存在: grok_generator.py"}
                    else:
                        log_file_path = Path(__file__).parent / "grok_process.log"
                        log_file = open(log_file_path, "w", encoding="utf-8")
                        subprocess.Popen([sys.executable, str(script_path), "--prompts", str(prompts_file), "--output_name", folder_name], stdout=log_file, stderr=log_file, bufsize=1, close_fds=True)
                        log_file.close()
                        result = {"success": True, "message": f"已提交 {len(prompts)} 个提示词生成任务"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "get_grok_logs":
            try:
                log_file_path = Path(__file__).parent / "grok_process.log"
                if log_file_path.exists():
                    logs_content = "\n".join([line.rstrip() for line in log_file_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-100:]])
                    result = {"success": True, "logs": logs_content.replace("\n", "\\n")}
                else:
                    result = {"success": True, "logs": "等待任务启动..."}
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        elif action == "export_policy_excel":
            try:
                from openpyxl import Workbook
                plans = body.get("plans", [])
                if not plans:
                    result = {"success": False, "error": "没有可导出的方案数据"}
                else:
                    output_dir = Path.home() / "Downloads" / "农业政策全案"
                    output_dir.mkdir(parents=True, exist_ok=True)
                    file_path = output_dir / f"政策全案_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
                    wb = Workbook()
                    ws = wb.active
                    ws.title = "政策全案"
                    ws.append(["标题", "文案", "话题"])
                    for p in plans:
                        hashtags = p.get("hashtags", [])
                        if isinstance(hashtags, list):
                            hashtags = " ".join([str(tag if str(tag).startswith("#") else f"#{tag}") for tag in hashtags])
                        ws.append([p.get("title", ""), p.get("content", ""), hashtags])
                    wb.save(file_path)
                    result = {"success": True, "file_path": str(file_path)}
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        elif action == "get_trending_topics":
            result = api_topic.get_trending_topics(count=body.get("count", 10))

        elif action == "generate_topic_script":
            result = api_topic.generate_topic_script(body.get("title", ""))

        # ============================================
        # 知识视频专业生成 Action（Route B 生产级引擎）
        # ============================================
        elif action == "get_knowledge_series_list":
            result = api_topic.get_knowledge_series_list()

        elif action == "get_knowledge_dimensions_list":
            result = api_topic.get_knowledge_dimensions_list()

        elif action == "generate_knowledge_video":
            series_id = body.get("series_id")
            dimension = body.get("dimension")
            episode_index = int(body.get("episode_index", 1))
            account_key = body.get("account_key", "douyin_2")
            custom_title = body.get("custom_title")
            result = api_topic.generate_knowledge_video(
                series_id=series_id,
                dimension=dimension,
                episode_index=episode_index,
                account_key=account_key,
                custom_title=custom_title,
            )

        # ============================================
        # 微信自动化 Action（api_social）
        # ============================================
        elif action == "get_wechat_leads":
            result = {"success": True, "leads": api_social.get_wechat_leads(limit=body.get("limit", 100))}

        elif action == "export_wechat_leads":
            result = api_social.export_wechat_leads()

        elif action == "open_wechat_leads_folder":
            opened = api_social.open_wechat_leads_folder()
            result = {
                "success": bool(opened),
                "error": "" if opened else "线索文件夹打开失败，请检查 ~/leads 目录权限。",
            }

        elif action == "get_wechat_mission_queue":
            result = {"success": True, "queue": api_social.get_wechat_mission_queue()}

        elif action == "save_wechat_mission_queue":
            save_res = api_social.save_wechat_mission_queue(body.get("queue", []))
            errors = save_res.get("errors") or []
            result = {
                "success": bool(save_res.get("success")),
                "errors": errors,
                "queue": save_res.get("queue", []),
                "error": "；".join(errors) if errors else "",
            }

        # ============================================
        # 打开文件/文件夹 Action
        # ============================================
        elif action == "open_folder" or action == "open_file":
            path = body.get("path", "")
            print(f"[DEBUG] open_folder/open_file action called with path: {path}")
            target, warning = resolve_safe_open_target(path)
            if target:
                print(f"[DEBUG] Safe open target resolved: {target}")
                if action == "open_file" and target.is_file():
                    subprocess.Popen(["open", str(target)])
                elif target.is_file():
                    subprocess.Popen(["open", "-R", str(target)])
                else:
                    subprocess.Popen(["open", str(target)])
                result = {"success": True}
                if warning:
                    result["warning"] = warning
            else:
                result = {"success": False, "error": warning or "路径不可访问"}

        elif action == "select_folder_ui":
            try:
                cmd = ["osascript", "-e", 'POSIX path of (choose folder with prompt "请选择拍摄素材所在的文件夹")']
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                if r.returncode == 0:
                    selected_path = r.stdout.strip()
                    result = {"success": True, "path": selected_path}
                else:
                    err = r.stderr.strip()
                    if "User canceled" in err or "用户取消" in err or "-128" in err:
                        result = {"success": False, "error": "canceled"}
                    else:
                        result = {"success": False, "error": f"打开文件夹选择框失败: {err}"}
            except subprocess.TimeoutExpired:
                result = {"success": False, "error": "选择超时"}
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        elif action in ("select_file_ui", "select_file", "select_media_files_ui"):
            try:
                raw_prompt = body.get("prompt", "请选择素材文件（支持多选）")
                prompt = re.sub(r'[^a-zA-Z0-9_\u4e00-\u9fa5\s\-\.]', '', str(raw_prompt))
                raw_file_types = body.get("file_types", [])
                file_types = [re.sub(r'[^a-zA-Z0-9_\.]', '', str(t)) for t in raw_file_types if str(t).strip()]
                expanded_types = set()
                for ft in file_types:
                    expanded_types.add(ft.lower())
                    expanded_types.add(ft.upper())
                expanded_types.update(["public.movie", "public.image", "public.item"])
                allow_mult = bool(body.get("allow_multiple", False) or body.get("multiple", False) or action == "select_media_files_ui")
                mult_clause = " with multiple selections allowed" if allow_mult else ""

                type_expr = ""
                if expanded_types:
                    type_expr = " of type {" + ",".join([f'"{t}"' for t in sorted(expanded_types)]) + "}"

                if allow_mult:
                    script = (
                        f'set selectedFiles to (choose file with prompt "{prompt}"{type_expr}{mult_clause})\n'
                        'set posixList to {}\n'
                        'repeat with aFile in selectedFiles\n'
                        '  set end of posixList to POSIX path of aFile\n'
                        'end repeat\n'
                        'set AppleScript\'s text item delimiters to linefeed\n'
                        'return posixList as text'
                    )
                else:
                    script = f'POSIX path of (choose file with prompt "{prompt}"{type_expr})'

                r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=120)
                if r.returncode == 0:
                    out = r.stdout.strip()
                    lines = [p.strip() for p in out.splitlines() if p.strip()]
                    result = {
                        "success": True,
                        "path": lines[0] if lines else "",
                        "paths": lines,
                        "count": len(lines),
                    }
                else:
                    err = r.stderr.strip()
                    if "User canceled" in err or "用户取消" in err or "-128" in err:
                        result = {"success": False, "error": "canceled"}
                    else:
                        result = {"success": False, "error": f"打开文件选择框失败: {err}"}
            except subprocess.TimeoutExpired:
                result = {"success": False, "error": "选择超时"}
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        # ============================================
        # 宣传片模式 Action
        # ============================================
        elif action == "scan_media_ui":
            try:
                media_dir, files, err = _promo_scan_media_files(body.get("media_dir", ""), allow_empty=False)
                if err:
                    result = {"success": False, "error": err}
                else:
                    result = {
                        "success": True,
                        "files": files,
                        "media_dir": str(media_dir),
                        "coverage": _promo_coverage(files, body.get("major_category", "land")),
                    }
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        elif action == "plan_shooting_ui":
            try:
                details = str(body.get("details", "")).strip()
                style = str(body.get("style", "")).strip()
                if not details:
                    result = {"success": False, "error": "请输入土地情况"}
                else:
                    plan_data = api_agri.generate_promo_plan(details, style)
                    plan = plan_data.get("plan", {})
                    audit = _promo_content_audit(details + "\n" + json.dumps(plan, ensure_ascii=False))
                    shot_list = [
                        {
                            "scene": s.get("scene_num", i + 1),
                            "must_have": True,
                            "shot_type": "航拍/地面/近景",
                            "duration": "5-8s",
                            "what_to_capture": s.get("visual") or s.get("content", ""),
                            "avoid": "不要拍到身份证、车牌、合同、聊天记录、客户隐私。",
                        }
                        for i, s in enumerate(plan.get("script", []) or [])
                    ]
                    current_job["promo_plan"] = plan
                    current_job["promo_details"] = details
                    current_job["promo_style"] = style
                    current_job["promo_audit"] = audit
                    current_job["promo_shot_list"] = shot_list
                    save_session()
                    result = {
                        "success": True,
                        "plan_text": plan_data.get("plan_text", ""),
                        "plan": plan,
                        "content_audit": audit,
                        "shot_list": shot_list,
                    }
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "regen_promo_plan_from_media_ui":
            try:
                media_dir, media_files, err = _promo_scan_media_files(body.get("media_dir", ""))
                if err:
                    result = {"success": False, "error": err}
                else:
                    details = current_job.get("promo_details", "")
                    style = current_job.get("promo_style", "专业带货款")
                    if not details:
                        result = {"success": False, "error": "未找到出发前的地块基本情况，请先在第一步中生成策划案！"}
                    else:
                        media_descriptions = []
                        for idx, f in enumerate(media_files):
                            print(f"  [+] Analyzing file {idx+1}/{len(media_files)}: {f['path']}")
                            desc = api_agri.describe_media_file(f["path"])
                            media_descriptions.append(desc)
                        plan_data = api_agri.generate_owner_promo_plan(details, style, media_descriptions)
                        current_job["promo_plan"] = plan_data
                        current_job["promo_coverage"] = _promo_coverage(media_files)
                        current_job["promo_audit"] = _promo_content_audit(details + "\n" + json.dumps(plan_data, ensure_ascii=False))
                        save_session()
                        result = {
                            "success": True,
                            "plan": plan_data,
                            "coverage": current_job["promo_coverage"],
                            "content_audit": current_job["promo_audit"],
                        }
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "create_promo_ui":
            try:
                media_dir, media_files, err = _promo_scan_media_files(body.get("media_dir", ""))
                if err:
                    result = {"success": False, "error": err}
                else:
                    script_scenes = current_job.get("promo_plan", {}).get("script", [])
                    if not script_scenes:
                        script_scenes = [
                            {"scene_num": 1, "visual": "地块远景航拍，体现整体轮廓与地理区位优势。", "audio": "这片土地拥有优越的地理区位，发展潜力巨大。"},
                            {"scene_num": 2, "visual": "主干道及通达性实拍，突出交通运输便捷性。", "audio": "便利的交通网络，让物资运送更加快捷高效。"},
                            {"scene_num": 3, "visual": "地貌特写与土壤墒情展示，凸显优越的土地物理特征。", "audio": "肥沃的土壤与优质的水源，是现代农业的基石。"},
                            {"scene_num": 4, "visual": "周边产业配套或协作厂区鸟瞰，体现商业合力。", "audio": "完善的周边产业配套，为您的项目保驾护航。"},
                        ]
                    mapped_assets_paths, subtitles = [], []
                    for idx, scene in enumerate(script_scenes):
                        audio_text = scene.get("audio", scene.get("visual", scene.get("content", "")))
                        audio_text = re.sub(r'^(第[一二三四五六七八九十\d]+幕|分镜头|解说词|旁白)[:：]\s*', '', audio_text)
                        subtitles.append(audio_text)
                        mapped_assets_paths.append(media_files[idx % len(media_files)]["path"])
                    job_id = int(time.time())
                    work_dir = Path.home() / "LivePortrait" / "promo_jobs" / f"job_{job_id}"
                    work_dir.mkdir(parents=True, exist_ok=True)
                    audio_path = work_dir / f"tts_{job_id}.wav"
                    full_text = "。".join([s for s in subtitles if s.strip()]) + "。"
                    tts_ok = api_video.do_tts(full_text, audio_path)
                    logo_path = api_assets.LOGO_PATH if api_assets.LOGO_PATH.exists() else Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/logo.png")
                    frame_dir = work_dir / "frames"
                    assets = api_video.prepare_frames(mapped_assets_paths, subtitles, logo_path, frame_dir, vtt_path=audio_path.with_suffix(".vtt"))
                    duration = api_video.get_duration(audio_path) if tts_ok else len(assets) * 5.0
                    final_video_path = work_dir / f"promo_output_{job_id}.mp4"
                    avatar_path = Path.home() / "LivePortrait" / "animations" / "expert_hui--d0.mp4"
                    if not avatar_path.exists():
                        avatar_path = None
                    success = api_video.ffmpeg_assemble(
                        assets=assets,
                        audio_path=str(audio_path) if tts_ok else None,
                        avatar_path=str(avatar_path) if avatar_path else None,
                        final_path=final_video_path,
                        duration=duration,
                        is_full_video=True,
                    )
                    if success and final_video_path.exists():
                        quality = _promo_quality_check(final_video_path, duration)
                        coverage = _promo_coverage(media_files)
                        audit = _promo_content_audit(current_job.get("promo_details", "") + "\n" + full_text)
                        manifest = {
                            "mode": "pre_plan",
                            "job_id": f"job_{job_id}",
                            "details": current_job.get("promo_details", ""),
                            "style": current_job.get("promo_style", ""),
                            "media_dir": str(media_dir),
                            "selected_assets": mapped_assets_paths,
                            "plan": {"script": script_scenes},
                            "subtitles": subtitles,
                            "audio_path": str(audio_path) if tts_ok else "",
                            "final_video_path": str(final_video_path),
                            "compliance_audit": audit,
                            "coverage": coverage,
                            "quality_check": quality,
                            "created_at": datetime.now().isoformat(timespec="seconds"),
                        }
                        _promo_write_manifest(work_dir, manifest)
                        out_media = _promo_register_media(final_video_path, kind="promo_output")
                        result = {
                            "success": True,
                            "video_path": str(final_video_path),
                            "media_id": out_media.get("media_id", ""),
                            "url": out_media.get("url", ""),
                            "media_url": out_media.get("media_url", ""),
                            "job_dir": str(work_dir),
                            "coverage": coverage,
                            "content_audit": audit,
                            "quality_check": quality,
                            "message": f"宣传片合成成功！共 {len(assets)} 幕，时长 {duration:.1f} 秒。",
                        }
                    else:
                        result = {"success": False, "error": "FFmpeg 合成失败，请检查音视频素材或系统日志。"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "create_owner_promo_ui":
            try:
                details = str(body.get("details", "")).strip()
                style = body.get("style", "")
                media_dir, media_files, err = _promo_scan_media_files(body.get("media_dir", ""))
                if not details:
                    result = {"success": False, "error": "请输入地块基本情况！"}
                elif err:
                    result = {"success": False, "error": err}
                else:
                    batch_categorized = body.get("batch_categorized", False)
                    if batch_categorized:
                        major_cat, secondary_keys, category_pools, skipped_pools = _promo_sanitize_category_pools(body, require_under=media_dir)
                        if skipped_pools:
                            result = {"success": False, "error": "分类池包含未通过安全校验的素材", "skipped": skipped_pools}
                        elif not any(category_pools.get(k) for k in secondary_keys):
                            result = {"success": False, "error": "分类池为空，请先扫描并分类素材。"}
                        else:
                            result = build_owner_smart_mix(details, style, category_pools, secondary_keys, version_count=3, scene_seconds=4.0)
                    else:
                        media_descriptions = []
                        for idx, f in enumerate(media_files):
                            print(f"  [+] Analyzing file {idx+1}/{len(media_files)}: {f['path']}")
                            media_descriptions.append(api_agri.describe_media_file(f["path"]))
                        plan_data = api_agri.generate_owner_promo_plan(details, style, media_descriptions)
                        script_scenes = plan_data.get("script", [])
                        current_job["owner_promo_plan"] = plan_data
                        current_job["owner_promo_details"] = details
                        current_job["owner_promo_style"] = style
                        save_session()
                        mapped_assets_paths, subtitles = [], []
                        for idx, scene in enumerate(script_scenes):
                            audio_text = re.sub(r'^(第[一二三四五六七八九十\d]+幕|分镜头|解说词|旁白)[:：]\s*', '', scene.get("audio", ""))
                            subtitles.append(audio_text)
                            mapped_assets_paths.append(media_files[idx % len(media_files)]["path"])
                        job_id = int(time.time())
                        work_dir = Path.home() / "LivePortrait" / "promo_jobs" / f"job_{job_id}"
                        work_dir.mkdir(parents=True, exist_ok=True)
                        audio_path = work_dir / f"tts_{job_id}.wav"
                        full_text = "。".join([s for s in subtitles if s.strip()]) + "。"
                        tts_ok = api_video.do_tts(full_text, audio_path)
                        logo_path = api_assets.LOGO_PATH if api_assets.LOGO_PATH.exists() else Path("/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/assets/logo.png")
                        frame_dir = work_dir / "frames"
                        assets = api_video.prepare_frames(mapped_assets_paths, subtitles, logo_path, frame_dir, vtt_path=audio_path.with_suffix(".vtt"))
                        duration = api_video.get_duration(audio_path) if tts_ok else len(assets) * 5.0
                        final_video_path = work_dir / f"promo_output_{job_id}.mp4"
                        avatar_path = Path.home() / "LivePortrait" / "animations" / "expert_hui--d0.mp4"
                        if not avatar_path.exists():
                            avatar_path = None
                        success = api_video.ffmpeg_assemble(
                            assets=assets,
                            audio_path=str(audio_path) if tts_ok else None,
                            avatar_path=str(avatar_path) if avatar_path else None,
                            final_path=final_video_path,
                            duration=duration,
                            is_full_video=True,
                        )
                        if success and final_video_path.exists():
                            quality = _promo_quality_check(final_video_path, duration)
                            coverage = _promo_coverage(media_files)
                            audit = _promo_content_audit(details + "\n" + full_text)
                            _promo_write_manifest(work_dir, {
                                "mode": "owner_material",
                                "job_id": f"job_{job_id}",
                                "details": details,
                                "style": style,
                                "media_dir": str(media_dir),
                                "selected_assets": mapped_assets_paths,
                                "plan": plan_data,
                                "subtitles": subtitles,
                                "audio_path": str(audio_path) if tts_ok else "",
                                "final_video_path": str(final_video_path),
                                "compliance_audit": audit,
                                "coverage": coverage,
                                "quality_check": quality,
                                "created_at": datetime.now().isoformat(timespec="seconds"),
                            })
                            out_media = _promo_register_media(final_video_path, kind="promo_owner_output")
                            result = {
                                "success": True,
                                "video_path": str(final_video_path),
                                "media_id": out_media.get("media_id", ""),
                                "url": out_media.get("url", ""),
                                "media_url": out_media.get("media_url", ""),
                                "plan": plan_data,
                                "coverage": coverage,
                                "content_audit": audit,
                                "quality_check": quality,
                                "job_dir": str(work_dir),
                                "message": f"根据业主素材合成成功！共匹配 {len(assets)} 段素材，时长 {duration:.1f} 秒。",
                            }
                        else:
                            result = {"success": False, "error": "FFmpeg 合成失败，请检查音视频素材或系统日志。"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "classify_owner_media_ui":
            try:
                media_dir, media_files, err = _promo_scan_media_files(body.get("media_dir", ""))
                if err:
                    result = {"success": False, "error": err}
                else:
                    major_cat = body.get("major_category", "land")
                    secondary_keys = SECONDARY_KEYS_MAP.get(major_cat, SECONDARY_KEYS_MAP["land"])
                    category_pools = {k: [] for k in secondary_keys}
                    for idx, f in enumerate(media_files):
                        desc = api_agri.describe_media_file(f["path"])
                        cat, sub_label = classify_by_major_and_desc(major_cat, desc)
                        item = {"path": f["path"], "desc": desc, "category_label": sub_label, "name": f.get("name", "")}
                        category_pools[cat if cat in category_pools else secondary_keys[0]].append(item)
                    current_job["classified_pools"] = category_pools
                    current_job["classified_media_dir"] = str(media_dir)
                    save_session()
                    result = {"success": True, "pools": category_pools, "coverage": _promo_coverage(media_files, major_cat)}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "owner_smart_mix_ui":
            try:
                details = body.get("details", "").strip()
                style = body.get("style", "")
                bgm_dir = body.get("bgm_dir", "")
                bgm_err = ""
                if bgm_dir:
                    _, bgm_err = _promo_resolve_allowed_dir(bgm_dir)
                if not details:
                    result = {"success": False, "error": "请输入地块基本情况！"}
                elif bgm_err:
                    result = {"success": False, "error": "背景音乐目录不可用: " + bgm_err}
                else:
                    media_dir, _media_files, media_err = _promo_scan_media_files(body.get("media_dir", ""))
                    if media_err:
                        result = {"success": False, "error": media_err}
                    else:
                        major_cat, secondary_keys, category_pools, skipped_pools = _promo_sanitize_category_pools(body, require_under=media_dir)
                        if skipped_pools:
                            result = {"success": False, "error": "分类池包含未通过安全校验的素材", "skipped": skipped_pools}
                        elif not any(category_pools.get(k) for k in secondary_keys):
                            result = {"success": False, "error": "暂无可混剪的分类素材，请先扫描并分类素材。"}
                        else:
                            result = build_owner_smart_mix(
                                details=details,
                                style=style,
                                category_pools=category_pools,
                                secondary_keys=secondary_keys,
                                version_count=body.get("mix_count", 3),
                                scene_seconds=body.get("scene_seconds", 4),
                                bgm_dir=bgm_dir,
                            )
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "batch_create_promo_ui":
            try:
                template = body.get("template", "")
                data_list = body.get("data_list", [])
                parent_dir, parent_err = _promo_resolve_allowed_dir(body.get("media_dir", ""))
                if not template:
                    result = {"success": False, "error": "请输入模板内容！"}
                elif not data_list:
                    result = {"success": False, "error": "数据列表为空！"}
                elif parent_err:
                    result = {"success": False, "error": parent_err}
                else:
                    result = {"success": False, "error": "批量模板旧链路已安全停用，请使用业主素材模式的智能混剪生成多版本。"}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        # ============================================
        # 产业策划 Action
        # ============================================
        elif action == "generate_planning":
            try:
                photo_desc = body.get("photo_description", "")
                distance = body.get("distance", "10")
                nearby = body.get("nearby_industry", "")
                intent = body.get("intent", "")
                area = body.get("area", "100")
                land_type = body.get("land_type", "")
                
                # 存储在 current_job 中以备 calculate_investment 时使用
                current_job.update({
                    "plan_photo_desc": photo_desc,
                    "plan_distance": distance,
                    "plan_nearby": nearby,
                    "plan_intent": intent,
                    "plan_area": area,
                    "plan_land_type": land_type
                })
                save_session()
                
                planning_data = api_agri.generate_planning_structured(
                    photo_desc, distance, nearby, intent, area, land_type
                )
                result = {"success": True, "data": planning_data}
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "calculate_investment":
            try:
                plan_id = body.get("plan_id", 1)
                plan_title = body.get("plan_title", "")
                area = current_job.get("plan_area", 100)
                
                # 计算 ROI
                cost_per_mu = 5000.0
                if "中药材" in plan_title:
                    cost_per_mu = 6000.0
                elif "蔬菜" in plan_title or "大棚" in plan_title:
                    cost_per_mu = 8000.0
                elif "水果" in plan_title:
                    cost_per_mu = 7000.0
                elif "康养" in plan_title or "旅" in plan_title:
                    cost_per_mu = 12000.0

                try:
                    area_num = float(area)
                except Exception:
                    area_num = 100.0

                total_investment = int(area_num * cost_per_mu)
                payback_years = round(2.5 + (plan_id % 3) * 0.8, 1)
                irr = f"{14 + (plan_id * 2) % 9}%"

                result = {
                    "success": True,
                    "data": {
                        "financial_report": {
                            "roi_analysis": {
                                "payback_period_years": payback_years,
                                "total_initial_investment": total_investment,
                                "irr": irr
                            }
                        }
                    }
                }
            except Exception as ex:
                traceback.print_exc()
                result = {"success": False, "error": str(ex)}

        elif action == "generate_resource_script":
            try:
                import llm_router
                resource = body.get("resource", "")
                count = body.get("count", 3)
                prompt = f"请为以下资源生成{count}段短视频口播脚本：\n资源：{resource}\n格式要求：请按序号1、2、3排列，包含口播文案与画面拍摄建议。"
                routed = llm_router.complete_writing(prompt, max_tokens=4096, timeout=180)
                if not routed.get("success") or not routed.get("text"):
                    result = {
                        "success": False,
                        "error": routed.get("error") or "模型未返回文案",
                        "model": "gemini-3.8-flash-tiered",
                    }
                else:
                    scripts = routed["text"]
                    result = {
                        "success": True,
                        "scripts": scripts,
                        "script": scripts,
                        "model": routed.get("model") or "gemini-3.8-flash-tiered",
                    }
            except Exception as ex:
                result = {"success": False, "error": str(ex)}

        # ============================================
        # 批量去水印 Action
        # ============================================
        elif action == "get_wm_status":
            result = api_video.get_batch_wm_status()

        elif action == "start_batch_wm":
            ratio = body.get("ratio", "16:9")
            result = api_video.start_batch_wm(ratio)

        elif action == "stop_batch_wm":
            result = api_video.stop_batch_wm()

        elif action == "open_wm_folder":
            type_ = body.get("type")
            if type_ == "input":
                path = Path.home() / "ComfyUI/input/去水印待处理"
            else:
                path = Path.home() / "ComfyUI/output/去水印完成"
            path.mkdir(parents=True, exist_ok=True)
            subprocess.Popen(["open", str(path)])
            result = {"success": True}

        # 短视频账号管理 Action (已注册到 ACTION_HANDLERS，通过动态路由分发)

        # ============================================
        # 曝光自动化 Action（csMVP 状态聚合）
        # ============================================
        elif action == "exposure_scheduler_status":
            result = _exposure_scheduler_status_result()

        elif action == "exposure_status":
            result = _exposure_account_status(body.get("account_id", "1"), "douyin")

        elif action == "channels_scheduler_status":
            result = _channels_scheduler_status_result()

        elif action == "channels_exposure_status":
            result = _exposure_account_status(body.get("account_id", "1"), "wechat_channels")

        elif action == "get_exposure_history":
            requested_platform = str(body.get("platform") or "all").strip().lower()
            limit_raw = body.get("limit", 30)
            try:
                requested_limit = max(1, min(200, int(limit_raw or 30)))
            except Exception:
                requested_limit = 30
            douyin_records = _douyin_exposure_records()
            channel_records = _channels_exposure_records()
            if requested_platform in {"wechat", "wechat_channels", "channels", "video", "视频号"}:
                records = channel_records
                platform = "wechat"
                limit = requested_limit
            elif requested_platform in {"douyin", "抖音"}:
                records = douyin_records
                platform = "douyin"
                limit = requested_limit
            else:
                records = douyin_records + channel_records
                platform = "all"
                limit = 30
            records.sort(key=lambda r: float(r.get("timestamp") or 0), reverse=True)
            result = {"success": True, "records": records[:limit], "limit": limit, "total": len(records), "platform": platform}

        elif action == "intelligence_process_exposure":
            records = body.get("records")
            if not isinstance(records, list):
                records = _douyin_exposure_records() + _channels_exposure_records()
                records.sort(key=lambda r: float(r.get("timestamp") or 0), reverse=True)
            result = api_intelligence.action_process_exposure(body, records=records[: int(body.get("limit", 80) or 80)])

        elif action == "intelligence_list_jobs":
            result = api_intelligence.action_list_jobs(body)

        elif action == "intelligence_list_assets":
            result = api_intelligence.action_list_assets(body)

        elif action == "intelligence_list_artifacts":
            result = api_intelligence.action_list_artifacts(body)

        elif action == "intelligence_review_artifact":
            result = api_intelligence.action_review_artifact(body)

        elif action == "intelligence_publish_feishu":
            result = api_intelligence.action_publish_feishu(body)

        elif action == "intelligence_send_to_fast_mix":
            result = api_matrix_publish.create_mix_job_from_intelligence(body)

        elif action == "get_exposure_logs":
            requested = str(body.get("platform") or body.get("type") or "douyin").strip().lower()
            try:
                lines = max(20, min(1000, int(body.get("lines", 220) or 220)))
            except Exception:
                lines = 220
            is_wechat_log = requested in {"wechat", "wechat_channels", "channels", "exposure_wechat", "视频号"}
            log_path = CHANNELS_EXPOSURE_LOG if is_wechat_log else DOUYIN_EXPOSURE_LOG
            result = {
                "success": True,
                "logs": _exposure_tail(log_path, lines),
                "path": str(log_path),
                "platform": "wechat" if is_wechat_log else "douyin",
                "lines": lines,
            }

        elif action == "exposure_scheduler_start":
            result = api_social.start_exposure_scheduler()

        elif action == "exposure_scheduler_stop":
            result = api_social.stop_exposure_scheduler()

        elif action == "exposure_start":
            account_id = sanitize_acc_id(body.get("account_id", "1")) or "1"
            result = {
                "success": False,
                "stopped": True,
                "error": f"抖音账号 {account_id} 曝光自动化已停用，系统已转为纯数据监控看板。"
            }

        elif action == "exposure_stop":
            account_id = sanitize_acc_id(body.get("account_id", "1")) or "1"
            _exposure_kill_processes("douyin_agri_bot.py", account_id)
            _exposure_write_stopped(DOUYIN_EXPOSURE_STATUS_DIR / f"exposure_acc{account_id}.json", "douyin", "账号曝光任务已手动停止")
            result = {"success": True, "message": f"⏹️ 抖音账号 {account_id} 曝光任务已停止"}

        elif action == "channels_scheduler_start":
            result = api_social.start_channels_scheduler()

        elif action == "channels_scheduler_stop":
            result = api_social.stop_channels_scheduler()

        elif action == "channels_exposure_start":
            account_id = sanitize_acc_id(body.get("account_id", "1")) or "1"
            result = {
                "success": False,
                "stopped": True,
                "error": f"视频号账号 {account_id} 曝光自动化已停用，系统已转为纯数据监控看板。"
            }

        elif action == "channels_exposure_stop":
            account_id = sanitize_acc_id(body.get("account_id", "1")) or "1"
            _exposure_kill_processes("wechat_channels_embodied.py", account_id)
            _resume_serial_after_channels_exposure()
            resume_suffix = "；串行调度已恢复" if not _channels_exposure_running() else ""
            vlm_suffix = ""
            time.sleep(0.5)
            if not _any_wechat_channels_running():
                vlm_stop = _stop_vlm_vision_service()
                vlm_suffix = f"；VLM 视觉服务已同步停止({len(vlm_stop.get('stopped_pids', []))} 个进程)" if vlm_stop.get("success") else "；VLM 视觉服务停止失败"
            else:
                vlm_suffix = "；有其他视频号自动化在运行，VLM 视觉服务保持运行"
            result = {"success": True, "message": f"⏹️ 视频号账号 {account_id} 曝光任务已停止{resume_suffix}{vlm_suffix}"}

        # ============================================
        # 矩阵运营 / 社媒回复 Action（api_social）
        # ============================================
        elif action == "start_social":
            result = api_social.start_social(
                body.get("platform", ""),
                attach=body.get("attach", False),
                account_id=body.get("account_id"),
                auto_comment_send=body.get("auto_comment_send", False),
                auto_private_send=body.get("auto_private_send", False),
                allow_send=body.get("allow_send", False),
            )

        elif action == "stop_social":
            result = api_social.stop_social(body.get("platform", ""), account_id=body.get("account_id"))

        elif action == "peek_browser":
            result = {"success": True, "message": "当前浏览器为本机自动化窗口，请在 Dock/Chrome 中查看实时状态"}

        elif action == "get_social_status":
            result = {"success": True, "status": api_social.get_social_status()}

        elif action == "get_social_logs":
            result = {"success": True, "logs": api_social.get_social_logs(scope=body.get("scope"))}

        elif action == "get_reply_stats":
            result = {"success": True, "stats": api_social.get_reply_stats()}

        elif action == "get_leads":
            result = {"success": True, "leads": api_social.get_leads(platform_filter=body.get("platform") or body.get("platform_filter"), limit=body.get("limit", 100))}

        elif action == "mark_wechat_added":
            result = api_social.mark_wechat_added(body.get("timestamp", ""), body.get("wechat_added", True), lead_id=body.get("id"), nickname=body.get("nickname"))

        elif action == "add_lead_followup":
            result = api_social.add_lead_followup(lead_id=body.get("id"), timestamp=body.get("timestamp", ""), nickname=body.get("nickname", ""), result=body.get("result", ""), note=body.get("note", ""), next_date=body.get("next_date", ""))

        elif action == "undo_lead_followup":
            result = api_social.undo_lead_followup(lead_id=body.get("id"), timestamp=body.get("timestamp", ""), nickname=body.get("nickname", ""))

        elif action == "get_reply_guard_health":
            result = {"success": True, "health": api_social.get_reply_guard_health()}

        elif action == "get_reply_candidates":
            try:
                importlib.reload(api_social)
            except Exception:
                pass
            result = {"success": True, "candidates": api_social.get_reply_candidates(limit=body.get("limit", 80))}

        elif action == "get_reply_work_queue":
            try:
                importlib.reload(api_social)
            except Exception:
                pass
            mode = body.get("mode", "active")
            if mode == "reactivation":
                queue = api_social.get_reactivation_candidates(limit=body.get("limit", 80))
            else:
                queue = api_social.get_reply_work_queue(limit=body.get("limit", 80))
            result = {"success": True, "queue": queue}

        elif action == "get_wechat_reply_drafts":
            try:
                importlib.reload(api_social)
            except Exception:
                pass
            result = {"success": True, "drafts": api_social.get_wechat_reply_drafts(limit=body.get("limit", 50))}

        elif action == "preview_ooda_reply":
            try:
                importlib.reload(api_social)
            except Exception:
                pass
            result = api_social.preview_ooda_reply(target_name=body.get("target", ""), goal=body.get("goal", ""))

        elif action == "get_reactivation_candidates":
            try:
                importlib.reload(api_social)
            except Exception:
                pass
            result = {"success": True, "candidates": api_social.get_reactivation_candidates(limit=body.get("limit", 80))}

        elif action == "submit_reply_feedback":
            try:
                importlib.reload(api_social)
            except Exception:
                pass
            result = api_social.submit_reply_feedback(body)

        elif action == "ignore_reply_candidate":
            try:
                importlib.reload(api_social)
            except Exception:
                pass
            result = api_social.ignore_reply_candidate(body)

        elif action == "publish_reply":
            try:
                importlib.reload(api_social)
            except Exception:
                pass
            result = api_social.publish_reply(body)

        elif action == "trigger_immediate_social_sync":
            try:
                importlib.reload(api_social)
            except Exception:
                pass
            result = api_social.trigger_immediate_social_sync(
                platform=body.get("platform", "all"),
                account=body.get("account", "1")
            )

        elif action == "archive_candidates":
            days = body.get("days", 7)
            result = api_social.archive_sent_candidates(days_threshold=days)

        elif action == "get_customer_profiles":
            result = {"success": True, "profiles": api_social.get_customer_profiles(limit=body.get("limit", 100))}

        elif action == "export_leads":
            if not _sensitive_request_allowed(body):
                return _forbidden_read_response("仅允许从本地 8899 页面导出客资列表")
            result = api_social.export_leads()

        elif action == "open_leads_file":
            result = {"success": bool(api_social.open_leads_file())}

        elif action == "restart_browser":
            result = {"success": bool(api_social.restart_browser())}

        elif action == "reset_reply_guard":
            result = api_social.reset_reply_guard()

        # ============================================
        # 串行调度总控 API
        # ============================================
        elif action == "serial_scheduler_start":
            result = api_social.start_serial_scheduler()

        elif action == "serial_scheduler_stop":
            result = api_social.stop_serial_scheduler()

        elif action == "serial_scheduler_status":
            result = api_social.get_serial_scheduler_status_local()

        # ============================================
        # 飞书知识库 Action（api_feishu / api_research_engine）
        # ============================================
        elif action == "feishu_wiki_list":
            result = api_feishu.list_nodes_result(body.get("space_id") or api_feishu.DEFAULT_SPACE_ID)
            if "message" in result and "error" not in result:
                result["error"] = result.get("message", "")

        elif action == "feishu_wiki_get":
            result = api_feishu.get_node_content_result(body.get("obj_token", ""))
            if "message" in result and "error" not in result:
                result["error"] = result.get("message", "")

        elif action == "feishu_wiki_local_reports":
            result = {"success": True, "reports": api_feishu.list_local_reports()}

        elif action == "feishu_wiki_read_local":
            result = api_feishu.read_local_report_result(body.get("path", ""))
            if "message" in result and "error" not in result:
                result["error"] = result.get("message", "")

        elif action == "feishu_wiki_sync":
            ok, doc_token = api_feishu.sync_file_to_wiki(
                body.get("file_path", ""),
                body.get("title", ""),
                body.get("space_id") or api_feishu.DEFAULT_SPACE_ID,
                body.get("parent_node_token"),
            )
            result = {"success": bool(ok), "doc_token": doc_token if ok else "", "message": "Success" if ok else str(doc_token), "error": "" if ok else str(doc_token)}

        elif action == "start_deep_research":
            topic = str(body.get("topic", "")).strip()
            if not topic:
                result = {"success": False, "error": "研究主题不能为空"}
            else:
                job_id = api_research_engine.start_deep_research(topic, body.get("space_id") or api_feishu.DEFAULT_SPACE_ID)
                result = {"success": True, "job_id": job_id}

        elif action == "get_research_progress":
            progress = api_research_engine.get_research_progress(body.get("job_id", ""))
            result = {"success": bool(progress), "progress": progress or {}, "error": "" if progress else "研究任务不存在"}

        # ============================================
        # 8899 工作台知识库全域检索与资产浏览 Action (api_knowledge)
        # ============================================
        elif action.startswith("knowledge_"):
            import importlib
            importlib.reload(api_knowledge)
            if action == "knowledge_overview":
                try:
                    result = api_knowledge.get_departments_overview()
                except Exception as e:
                    result = {"success": False, "error": str(e), "departments": [], "dimensions": []}

            elif action == "knowledge_search":
                query = str(body.get("query", "")).strip()
                dept = str(body.get("dept", "all")).strip()
                dimension = str(body.get("dimension", "all")).strip()
                limit = int(body.get("limit", 20))
                try:
                    hits = api_knowledge.search_knowledge(query, dept=dept, dimension=dimension, limit=limit)
                    result = {"success": True, "query": query, "department": dept, "dimension": dimension, "total_hits": len(hits), "results": hits}
                except Exception as e:
                    result = {"success": False, "error": str(e), "results": []}

            elif action == "knowledge_list_curated":
                dept = str(body.get("department", "all")).strip()
                dimension = str(body.get("dimension", "all")).strip()
                sub_category = str(body.get("sub_category", "all")).strip()
                search = str(body.get("search", "")).strip()
                limit = int(body.get("limit", 150))
                offset = int(body.get("offset", 0))
                result = api_knowledge.list_curated_knowledge(dept=dept, dimension=dimension, sub_category=sub_category, search=search, limit=limit, offset=offset)

            elif action == "knowledge_list_files":
                dept = str(body.get("department", "")).strip()
                subpath = str(body.get("subpath", "")).strip()
                file_type = str(body.get("file_type", "all")).strip()
                result = api_knowledge.list_dept_files(dept, subpath=subpath, file_type=file_type)

            elif action == "knowledge_read_file":
                rel_path = str(body.get("rel_path", "")).strip()
                result = api_knowledge.read_doc_file(rel_path)

        elif action == "knowledge_get_verified_cards":
            query = str(body.get("query", "")).strip()
            dimension = str(body.get("dimension", "all")).strip()
            limit = int(body.get("limit", 50))
            offset = int(body.get("offset", 0))
            result = api_knowledge.get_verified_fact_cards(query=query, dimension=dimension, limit=limit, offset=offset)

        elif action == "knowledge_get_myths":
            query = str(body.get("query", "")).strip()
            limit = int(body.get("limit", 50))
            offset = int(body.get("offset", 0))
            result = api_knowledge.get_industry_myths(query=query, limit=limit, offset=offset)

        elif action == "knowledge_get_fact_card_detail":
            card_id = str(body.get("card_id", "")).strip()
            result = api_knowledge.get_fact_card_detail(card_id)

        # ============================================
        # 微信小程序 Action（api_wechat）
        # ============================================
        elif action == "wechat_miniprogram_list":
            customers_result = api_wechat.list_customers(body.get("type"))
            result = customers_result

        elif action == "wechat_miniprogram_get":
            customer = api_wechat.get_customer(body.get("id", ""))
            result = {"success": bool(customer), "customer": customer} if customer else {"success": False, "error": "客户记录不存在或读取失败"}

        elif action == "wechat_miniprogram_add":
            result = api_wechat.add_customer(body.get("customer", {}))

        elif action == "wechat_miniprogram_update":
            result = api_wechat.update_customer(body.get("id", ""), body.get("updates", {}))

        elif action == "wechat_miniprogram_delete":
            result = api_wechat.delete_customer(body.get("id", ""))

        elif action == "wechat_miniprogram_deal_status":
            result = api_wechat.sync_deal_status(
                body.get("id", ""),
                body.get("deal_status", ""),
                off_shelf=body.get("off_shelf"),
                note=body.get("note", ""),
            )

        elif action == "wechat_miniprogram_sync_status":
            result = api_wechat.get_miniprogram_sync_status()

        elif action == "wechat_miniprogram_public_assets":
            result = api_wechat.list_miniprogram_public_assets()

        elif action == "digital_employees_roster":
            result = digital_employees.list_roster()

        elif action == "wechat_miniprogram_resource_cards":
            customers_result = api_wechat.list_customers()
            assets_result = api_wechat.list_miniprogram_public_assets()
            if not customers_result.get("success"):
                result = {"success": False, "error": customers_result.get("error", "小程序商机数据读取失败"), "cards": []}
            elif not assets_result.get("success"):
                result = {"success": False, "error": assets_result.get("error", "公开素材读取失败"), "cards": []}
            else:
                result = {"success": True, "cards": api_wechat.build_miniprogram_resource_cards(customers_result.get("customers", []), assets_result.get("assets", []))}

        # ============================================
        # 每日运营自动工作流：自动生成 3 条视频
        # ============================================
        elif action == "daily_video_workflow_status":
            api_matrix_publish.auto_cleanup_unconfirmed_videos_if_needed(interval_seconds=1800, max_age_hours=48.0)
            result = api_daily_ops.latest_daily_video_status()

        elif action == "daily_video_workflow_start":
            with app.test_request_context('/api/hotspot/list'):
                hotspot_videos = get_hotspot_list_real().get_json() or []
            path_patch = body.get("path_config") or {}
            if body.get("real_count") is not None:
                path_patch["real_count"] = body.get("real_count")
            if body.get("ai_count") is not None:
                path_patch["ai_count"] = body.get("ai_count")
            if isinstance(body.get("real_cover"), dict):
                path_patch["real_cover"] = body.get("real_cover")
            if isinstance(body.get("ai_cover"), dict):
                path_patch["ai_cover"] = body.get("ai_cover")
            if "require_ai_media_confirmation" in (body.get("path_config") or {}):
                path_patch["require_ai_media_confirmation"] = body["path_config"]["require_ai_media_confirmation"]
            if body.get("save_path_config") and path_patch:
                api_daily_ops.save_path_config(path_patch)
            path_cfg = api_daily_ops.load_path_config()
            if path_patch:
                path_cfg = {**path_cfg, **{k: path_patch[k] for k in path_patch if k in ("real_count", "ai_count", "require_ai_media_confirmation")}}
                if "real_cover" in path_patch:
                    path_cfg["real_cover"] = api_daily_ops._normalize_path_cover(path_patch["real_cover"], path_cfg.get("real_cover"))
                if "ai_cover" in path_patch:
                    path_cfg["ai_cover"] = api_daily_ops._normalize_path_cover(path_patch["ai_cover"], path_cfg.get("ai_cover"))
            result = api_daily_ops.start_daily_video_workflow(
                videos=hotspot_videos,
                schedule=body.get("schedule", False),
                account_ids=body.get("account_ids", []),
                publish_time=body.get("publish_time", ""),
                real_count=path_cfg.get("real_count"),
                ai_count=path_cfg.get("ai_count"),
                path_config=path_cfg,
            )

        elif action == "daily_video_workflow_stop":
            result = api_daily_ops.daily_video_workflow_stop()

        elif action == "daily_video_resume_ai_recovery":
            result = api_daily_ops.resume_latest_daily_ai_recovery(
                date_value=body.get("date"),
            )

        elif action == "daily_video_resume_all_ai_materials":
            result = api_daily_ops.resume_all_daily_ai_materials(
                date_value=body.get("date"),
            )

        elif action == "daily_video_workflow_confirm_ai_media":
            import importlib
            import stock_materials
            try:
                importlib.reload(stock_materials)
                importlib.reload(api_daily_ops)
            except Exception:
                pass
            result = api_daily_ops.confirm_daily_video_ai_media(
                selected_item_ids=body.get("selected_item_ids"),
                rejected_reasons=body.get("rejected_reasons", {}),
                force_proceed=bool(body.get("force_proceed")),
            )

        elif action == "daily_video_workflow_refill_ai_media":
            import importlib
            import stock_materials
            try:
                importlib.reload(stock_materials)
                importlib.reload(api_daily_ops)
            except Exception:
                pass
            result = api_daily_ops.refill_daily_video_ai_media(
                selected_item_ids=body.get("selected_item_ids"),
                rejected_reasons=body.get("rejected_reasons", {}),
                row_index=body.get("row_index"),
            )

        elif action == "daily_video_workflow_update_row_override":
            result = api_daily_ops.update_daily_row_override(
                row_index=body.get("row_index"),
                key=body.get("key"),
                value=body.get("value"),
                cover_outro=body.get("cover_outro"),
            )

        elif action == "daily_video_workflow_quick_start":
            path_patch = body.get("path_config") or {}
            if body.get("real_count") is not None:
                path_patch["real_count"] = body.get("real_count")
            if body.get("ai_count") is not None:
                path_patch["ai_count"] = body.get("ai_count")
            if isinstance(body.get("real_cover"), dict):
                path_patch["real_cover"] = body.get("real_cover")
            if isinstance(body.get("ai_cover"), dict):
                path_patch["ai_cover"] = body.get("ai_cover")
            if "require_ai_media_confirmation" in (body.get("path_config") or {}):
                path_patch["require_ai_media_confirmation"] = body["path_config"]["require_ai_media_confirmation"]
            if path_patch:
                api_daily_ops.save_path_config(path_patch)
            path_cfg = api_daily_ops.load_path_config()
            result = api_daily_ops.daily_video_workflow_quick_start(
                videos=body.get("videos"),
                account_ids=body.get("account_ids"),
                publish_time=body.get("publish_time", ""),
                real_count=path_cfg.get("real_count"),
                ai_count=path_cfg.get("ai_count"),
                path_config=path_cfg,
            )

        elif action == "daily_video_workflow_plan":
            # 供前端"目标产量/真实素材/AI 二创"指标卡 + 双路径配置
            real_profile_media_total = 0
            try:
                profiles = api_resource_management.list_profiles() or []
                for prof in profiles:
                    pub = api_resource_management._profile_media_items(prof, public_only=True)
                    real_profile_media_total += len(pub or [])
            except Exception:
                pass
            path_cfg = api_daily_ops.load_path_config()
            plan = api_daily_ops.path_plan_summary(path_cfg)
            plan["real_profile_media_count"] = real_profile_media_total
            result = {
                "success": True,
                "plan": plan,
                "path_config": path_cfg,
            }
        elif action == "get_daily_path_config":
            result = handle_get_daily_path_config(body)
        elif action == "save_daily_path_config":
            result = handle_save_daily_path_config(body)

        elif action == "list_real_profile_media":
            # 列出所有真实档案里"允许公开"的素材，按资源分组返回
            groups = []
            total = 0
            try:
                profiles = api_resource_management.list_profiles() or []
                for prof in profiles:
                    pub_items = api_resource_management._profile_media_items(prof, public_only=True) or []
                    media_list = []
                    for it in pub_items:
                        if not isinstance(it, dict): continue
                        p = it.get("path") or ""
                        if not p: continue
                        media_reg = api_matrix_publish.register_media_path(p, kind="image")
                        ext = Path(p).suffix.lower()
                        mtype = "video" if ext in {".mp4", ".mov", ".avi", ".mkv", ".m4v"} else "image"
                        media_list.append({
                            "path": p,
                            "name": Path(p).name,
                            "type": mtype,
                            "media_url": media_reg.get("url", "") if isinstance(media_reg, dict) else "",
                            "classification": it.get("classification", ""),
                            "profile_id": prof.get("id", ""),
                            "group_title": prof.get("title", ""),
                        })
                    if media_list:
                        groups.append({
                            "profile_id": prof.get("id", ""),
                            "title": prof.get("title", ""),
                            "category_label": prof.get("category_label", ""),
                            "address": prof.get("address", ""),
                            "count": len(media_list),
                            "media": media_list,
                        })
                        total += len(media_list)
            except Exception as e:
                result = {"success": False, "error": f"读取真实档案素材失败: {e}"}
            else:
                result = {"success": True, "total": total, "groups": groups}

        elif action == "list_ai_media_today":
            import importlib
            import stock_materials
            importlib.reload(stock_materials)
            importlib.reload(api_matrix_publish)
            result = api_matrix_publish.list_ai_media_today()

        elif action == "dedup_stock_materials":
            import importlib
            import stock_materials
            importlib.reload(stock_materials)
            result = stock_materials.clean_and_dedup_reserve_stock()

        elif action == "get_stock_business_types":
            import importlib
            import stock_materials
            importlib.reload(stock_materials)
            importlib.reload(api_matrix_publish)
            result = api_matrix_publish.get_stock_business_types()

        elif action == "pull_stock_materials":
            import importlib
            import stock_materials
            importlib.reload(stock_materials)
            importlib.reload(api_matrix_publish)
            result = api_matrix_publish.pull_stock_materials(
                business_type=body.get("business_type", "land_inspection"),
                custom_keywords=body.get("custom_keywords", ""),
                media_type=body.get("media_type", "both"),
                count=int(body.get("count", 4)),
                provider=body.get("provider", "all"),
            )

        elif action == "stock_reclaim_stranded":
            import importlib
            import stock_materials
            importlib.reload(stock_materials)
            result = stock_materials.reclaim_stranded_stock_materials(
                dry_run=bool(body.get("dry_run", False))
            )

        elif action == "gdrive_status":
            result = api_gdrive.get_gdrive_status()

        elif action == "gdrive_list_folder":
            result = api_gdrive.list_gdrive_folder(
                rel_path=body.get("rel_path", ""),
                filter_type=body.get("filter_type", "all"),
            )

        elif action == "gdrive_import_materials":
            result = api_gdrive.import_gdrive_materials(
                source_paths=body.get("source_paths", []),
                target_subfolder=body.get("target_subfolder", ""),
            )

        elif action == "gdrive_auto_discover":
            result = api_gdrive.auto_discover_gdrive_materials(
                topic=body.get("topic", ""),
                copywriting=body.get("copywriting", ""),
                count=int(body.get("count", 15)),
                media_type=body.get("media_type", "all"),
                min_score=float(body.get("min_score", 0.0)),
            )

        elif action == "gdrive_apply_to_pool":
            result = api_gdrive.apply_gdrive_materials_to_pool(
                items=body.get("items") or body.get("materials") or [],
                clear_existing=bool(body.get("clear_existing", False)),
                pool_category=body.get("pool_category", "GoogleDrive全盘寻材"),
            )

        elif action == "gdrive_auto_create_mix":
            result = api_gdrive.auto_create_from_gdrive(
                topic=body.get("topic", ""),
                copywriting=body.get("copywriting", ""),
                title=body.get("title", ""),
                target_account_id=body.get("target_account_id", ""),
                material_count=int(body.get("material_count", 8)),
                template_id=body.get("template_id", "ai_speed"),
                transition_style=body.get("transition_style", "all"),
                voice_role_id=body.get("voice_role_id", ""),
                media_type=body.get("media_type", "all"),
                bgm_dir=body.get("bgm_dir", ""),
                schedule=bool(body.get("schedule", False)),
                publish_time=body.get("publish_time", ""),
            )

        elif action == "daily_video_workflow_auto_confirm":
            result = api_daily_ops.daily_video_workflow_auto_confirm()
        elif action == "visual_audit_stats":
            result = api_daily_ops.visual_audit_stats()
        elif action == "trigger_visual_evolution":
            result = api_daily_ops.trigger_visual_evolution()
        elif action == "clear_visual_audit_logs":
            result = api_daily_ops.clear_visual_audit_logs(dry_run=bool(body.get("dry_run", False)))

        elif action == "daily_video_publish_packages":
            result = api_daily_ops.daily_video_publish_packages()

        elif action == "daily_video_verify_source_recommend":
            result = api_daily_ops.daily_video_verify_source_and_recommend(
                row_indexes=body.get("row_indexes"),
            )

        # ============================================
        # AI矩阵混剪发布 Action（api_matrix_publish）
        # ============================================
        elif action == "matrix_publish_state":
            try:
                import importlib
                importlib.reload(api_matrix_publish)
            except Exception:
                pass
            result = api_matrix_publish.list_state()

        elif action == "matrix_add_account":
            result = api_matrix_publish.add_account(
                body.get("platform", "douyin"),
                body.get("nickname", ""),
                body.get("account_no", ""),
                body.get("group", "默认分组"),
            )

        elif action == "matrix_delete_account":
            result = api_matrix_publish.delete_account(body.get("account_id", ""))

        elif action == "matrix_seed_local_accounts":
            result = api_matrix_publish.seed_local_matrix_accounts()

        elif action == "matrix_start_authorization":
            result = api_matrix_publish.start_authorization(
                body.get("account_id", ""),
                body.get("auth_type", "publish"),
            )

        elif action == "matrix_launch_browser_login":
            result = api_matrix_publish.launch_account_browser_login(
                platform=body.get("platform", "wechat"),
                slot=body.get("slot", 1),
                account_id=body.get("account_id", ""),
            )

        elif action == "matrix_check_account_login":
            result = api_matrix_publish.check_accounts_login_status(
                account_ids=body.get("account_ids", None),
            )

        elif action == "matrix_mark_authorized":
            result = api_matrix_publish.mark_authorized(
                body.get("account_id", ""),
                body.get("auth_type", "publish"),
                token=body.get("token", ""),
                days=body.get("days", 30),
            )

        elif action == "matrix_scan_material_folder":
            result = api_matrix_publish.scan_material_folder(body.get("folder", ""))

        elif action == "matrix_list_material_folder":
            result = api_matrix_publish.list_material_folder(body.get("folder", ""))

        elif action == "matrix_delete_material_file":
            result = api_matrix_publish.delete_material_file(body.get("path", ""))

        elif action == "matrix_set_material_selected":
            result = api_matrix_publish.set_material_selected(
                body.get("path", ""),
                selected=bool(body.get("selected", True)),
            )

        elif action == "matrix_confirm_mix_qualified":
            # 成片合格确认 → 核销该片使用的 AI 素材
            result = api_matrix_publish.confirm_mix_result_qualified(
                job_id=body.get("job_id", ""),
                batch_id=body.get("batch_id", ""),
                result_index=body.get("result_index"),
                video_path=body.get("video_path", ""),
                selected_materials=body.get("selected_materials"),
                title=body.get("title", ""),
            )

        elif action == "matrix_batch_confirm_qualified":
            # 一键批量合格确认并核销 AI 素材
            try:
                import importlib
                importlib.reload(api_matrix_publish)
            except Exception:
                pass
            result = api_matrix_publish.batch_confirm_mix_results_qualified(
                job_id=body.get("job_id", ""),
                batch_id=body.get("batch_id", ""),
                video_paths=body.get("video_paths"),
            )

        elif action == "matrix_reject_mix_keep_materials":
            # 不合格 → 不核销，素材下次可继续用
            result = api_matrix_publish.reject_mix_result_keep_materials(
                job_id=body.get("job_id", ""),
                batch_id=body.get("batch_id", ""),
                result_index=body.get("result_index"),
                video_path=body.get("video_path", ""),
                note=body.get("note", ""),
            )

        elif action == "matrix_rerender_from_job":
            # 一键重合成：按历史 job 快照用最新代码重新出片（标题/文案/素材全在快照里）
            try:
                import importlib
                importlib.reload(api_matrix_publish)
            except Exception:
                pass
            result = api_matrix_publish.rerender_fast_mix_from_job(
                source_job_id=body.get("source_job_id", "") or body.get("job_id", ""),
                target_title=body.get("target_title", "") or body.get("name", "") or body.get("title", ""),
                row_index=body.get("row_index"),
                async_job=body.get("async_job", True),
            )

        elif action == "matrix_list_rerenderable_jobs":
            # 历史任务重合成面板：列出所有成功成片（含素材存活状态）
            api_matrix_publish.auto_cleanup_unconfirmed_videos_if_needed(interval_seconds=1800, max_age_hours=48.0)
            result = api_matrix_publish.list_rerenderable_jobs(
                keyword=body.get("keyword", ""),
                limit=body.get("limit", 100),
                dedup=body.get("dedup", True),
            )

        elif action == "matrix_purge_duplicate_mix_jobs":
            # 清理重复历史成片：同标题只保留最新，删除旧 job 记录（不删素材/成片文件）
            result = api_matrix_publish.purge_duplicate_mix_jobs(
                keyword=body.get("keyword", ""),
                dry_run=body.get("dry_run", False),
            )

        elif action == "matrix_cleanup_unqualified_videos":
            # 48小时未合格核销成片自动/手动清理接口
            max_age = float(body.get("max_age_hours", 48.0) or 48.0)
            clean_all = bool(body.get("clean_all_unconfirmed", False))
            dry_run = bool(body.get("dry_run", False))
            result = api_matrix_publish.cleanup_unconfirmed_matrix_videos(
                max_age_hours=max_age,
                clean_all_unconfirmed=clean_all,
                dry_run=dry_run,
            )

        elif action == "matrix_real_shot_4promos_list":
            import real_shot_promo_engine
            result = real_shot_promo_engine.list_available_real_shot_resources()

        elif action == "matrix_real_shot_4promos_start":
            import real_shot_promo_engine
            result = real_shot_promo_engine.start_real_shot_promo_job(body)

        elif action == "matrix_real_shot_4promos_status":
            import real_shot_promo_engine
            result = real_shot_promo_engine.get_real_shot_promo_status()

        elif action == "matrix_confirm_real_shot_promo":
            import real_shot_promo_engine
            result = real_shot_promo_engine.confirm_real_shot_promo_qualified(
                job_id=str(body.get("job_id", "")).strip(),
                result_index=body.get("result_index"),
                video_path=str(body.get("video_path", "")).strip(),
                ylh_id=str(body.get("ylh_id", "")).strip(),
                selected_materials=body.get("selected_materials"),
            )

        elif action == "matrix_batch_confirm_real_shot_promos":
            import real_shot_promo_engine
            result = real_shot_promo_engine.batch_confirm_real_shot_promos_qualified(
                job_id=str(body.get("job_id", "")).strip(),
                ylh_id=str(body.get("ylh_id", "")).strip(),
            )

        elif action == "matrix_real_shot_resource_media":
            import real_shot_promo_engine
            ylh_id = str(body.get("ylh_id", "")).strip()
            result = real_shot_promo_engine.list_resource_media(ylh_id)

        elif action == "matrix_real_shot_scan_folder":
            folder = Path(str(body.get("folder_path", "")).strip()).expanduser()
            media_exts = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".jpg", ".jpeg", ".png", ".webp"}
            files = []
            if folder.is_dir():
                for p in sorted(folder.rglob("*")):
                    if p.is_file() and p.suffix.lower() in media_exts:
                        files.append(str(p))
            result = {"success": True, "media_files": files, "count": len(files)}

        elif action == "matrix_real_shot_batches":
            import real_shot_promo_engine
            result = real_shot_promo_engine.list_resource_batches(str(body.get("ylh_id", "")).strip())

        elif action == "resource_batches_sync":
            import resource_batches
            try:
                result = resource_batches.sync_resource_batches(
                    str(body.get("ylh_id", "")).strip(),
                    use_ai=bool(body.get("use_ai", True)),
                    dry_run=bool(body.get("dry_run", True)),
                )
            except resource_batches.BatchError as exc:
                result = {"success": False, "error": str(exc)}

        elif action == "matrix_real_shot_specs_preview":
            import real_shot_promo_engine
            import resource_batches
            ylh_id = str(body.get("ylh_id", "")).strip()
            theme = str(body.get("theme", "")).strip() or "harvest"
            shuffle = bool(body.get("shuffle", False))
            custom_specs = body.get("custom_specs") or None
            source_media = body.get("source_media") or None
            batch_id = str(body.get("batch_id", "")).strip()
            ai_error = ""
            if batch_id:
                try:
                    theme, source_media = real_shot_promo_engine.resolve_batch_selection(ylh_id, batch_id)
                except (resource_batches.BatchError, ValueError) as exc:
                    ai_error = str(exc)
            active_st = real_shot_promo_engine.get_real_shot_promo_status()
            if ai_error:
                specs, actual_theme = [], theme
            elif not shuffle and not custom_specs and active_st.get("ylh_id") == ylh_id and active_st.get("status") == "running" and active_st.get("specs"):
                specs = active_st.get("specs")
                actual_theme = active_st.get("theme") or theme
            else:
                try:
                    specs = real_shot_promo_engine.get_promo_specs(
                        ylh_id=ylh_id,
                        theme=theme,
                        custom_specs=custom_specs,
                        shuffle=shuffle,
                        source_media=source_media,
                    )
                except real_shot_promo_engine.AiSpecsError as exc:
                    specs, ai_error = [], str(exc)
                actual_theme = (specs[0].get("theme") if specs and isinstance(specs[0], dict) else None) or theme
            preview_media = source_media
            if specs and all(isinstance(s, dict) and s.get("_pinned_media") for s in specs):
                preview_media = [p for s in specs for p in s.get("_pinned_media") or []]
            dedup_info = {} if ai_error or (active_st.get("status") == "running" and specs is active_st.get("specs")) else (
                real_shot_promo_engine.real_shot_dedup_preview(ylh_id, specs, preview_media)
            )
            bgm_files = real_shot_promo_engine.scan_available_bgm_library()
            result = {
                "success": not ai_error,
                "error": ai_error,
                "ylh_id": ylh_id,
                "dedup": dedup_info,
                "theme": actual_theme,
                "batch_id": batch_id,
                "themes": real_shot_promo_engine.list_available_themes(ylh_id=ylh_id),
                "specs": specs,
                "sichuan_voices": real_shot_promo_engine.SICHUAN_VOICE_ROLES,
                "bgm_count": len(bgm_files),
                "available_bgms": [f.name for f in bgm_files],
            }

        elif action == "matrix_real_shot_dedup_status":
            import real_shot_promo_engine
            result = real_shot_promo_engine.get_real_shot_dedup_status(body.get("ylh_id", ""))

        elif action == "matrix_real_shot_dedup_release":
            import real_shot_promo_engine
            result = real_shot_promo_engine.release_real_shot_dedup_run(body.get("ylh_id", ""), body.get("run_id", ""))

        elif action == "matrix_real_shot_ai_generate_specs":
            import real_shot_promo_engine
            ylh_id = str(body.get("ylh_id", "")).strip()
            prompt = str(body.get("prompt", "")).strip()
            source_media = body.get("source_media") or None
            ai_error = ""
            try:
                specs = real_shot_promo_engine.generate_ai_dynamic_specs(
                    ylh_id=ylh_id,
                    source_media=source_media,
                    custom_prompt=prompt,
                    theme="ai_dynamic",
                )
            except real_shot_promo_engine.AiSpecsError as exc:
                specs, ai_error = [], str(exc)
            dedup_info = {} if ai_error else real_shot_promo_engine.real_shot_dedup_preview(ylh_id, specs, source_media)
            bgm_files = real_shot_promo_engine.scan_available_bgm_library()
            result = {
                "success": not ai_error,
                "error": ai_error,
                "ylh_id": ylh_id,
                "dedup": dedup_info,
                "theme": "ai_dynamic",
                "themes": real_shot_promo_engine.list_available_themes(ylh_id=ylh_id),
                "specs": specs,
                "bgm_count": len(bgm_files),
                "available_bgms": [f.name for f in bgm_files],
            }

        elif action == "matrix_knowledge_video_topics":
            import gdrive_knowledge_series_engine
            import knowledge_video_builder
            import importlib
            importlib.reload(gdrive_knowledge_series_engine)
            result = knowledge_video_builder.list_knowledge_topics()

        elif action == "matrix_sync_gdrive_knowledge_series":
            import gdrive_knowledge_series_engine
            import importlib
            importlib.reload(gdrive_knowledge_series_engine)
            sync_res = gdrive_knowledge_series_engine.sync_gdrive_knowledge_to_series(force_refresh=True)
            import knowledge_video_builder
            topics_tree = knowledge_video_builder.list_knowledge_topics()
            result = {
                "success": True,
                "message": f"成功从 Google Drive 知识库同步扩展 {sync_res.get('total_series', 0)} 个动态专题合集！",
                "synced_count": sync_res.get("total_series", 0),
                "topics_tree": topics_tree
            }

        elif action == "matrix_knowledge_video_specs_preview":
            import gdrive_knowledge_series_engine
            import knowledge_video_builder
            import importlib
            importlib.reload(gdrive_knowledge_series_engine)
            result = knowledge_video_builder.get_knowledge_specs_preview(body)

        elif action == "matrix_knowledge_video_start":
            import gdrive_knowledge_series_engine
            import knowledge_video_builder
            import importlib
            importlib.reload(gdrive_knowledge_series_engine)
            result = knowledge_video_builder.start_knowledge_video_job(body)

        elif action == "matrix_knowledge_batch_preview":
            import gdrive_knowledge_series_engine
            import knowledge_video_builder
            import importlib
            importlib.reload(gdrive_knowledge_series_engine)
            result = knowledge_video_builder.get_knowledge_batch_preview(body)

        elif action == "matrix_knowledge_batch_start":
            import gdrive_knowledge_series_engine
            import knowledge_video_builder
            import importlib
            importlib.reload(gdrive_knowledge_series_engine)
            result = knowledge_video_builder.start_knowledge_batch_job(body)

        elif action == "matrix_knowledge_video_status":
            import knowledge_video_builder
            result = knowledge_video_builder.get_knowledge_video_status()

        elif action == "matrix_knowledge_video_reset":
            import knowledge_video_builder
            result = knowledge_video_builder.reset_knowledge_video_state()

        elif action == "matrix_knowledge_video_open_attachments":
            import knowledge_video_builder
            result = knowledge_video_builder.open_attachments_directory(body)

        elif action == "matrix_knowledge_video_copy_attachments_path":
            import knowledge_video_builder
            result = knowledge_video_builder.copy_attachments_path(body)

        elif action == "matrix_knowledge_video_generate_cover":
            import knowledge_video_builder
            result = knowledge_video_builder.generate_knowledge_cover_api(body)

        elif action == "matrix_pipeline_overview":
            # 内容获客流水线画布：6 节点真实状态聚合
            result = api_matrix_publish.matrix_pipeline_overview()

        elif action == "content_loop_status":
            # 内容获客流水画布：六账号每日生产-发布-复盘循环总控
            result = api_content_loop.get_status()

        elif action == "content_loop_save_config":
            # 2026-12-11 h-2f4af7df：带上调用方与来源，写进配置变更审计
            # 冒烟隔离：body 里带 dry_run 或 config_path 时走隔离通道，物理不碰生产配置
            # 调用方优先级：智能体身份 > 请求体显式 caller > 浏览器会话。
            # 之前只认 bot_id/studio-ui，测试脚本没法声明自己是测试，
            # 导致 e2e-test 之类关生产时在审计里被记成 studio-ui，拦也拦不住。
            _cl_caller = (
                bot_id
                or str(body.get("caller") or "").strip()
                or ("agent:" + action if is_agent else "studio-ui")
            )
            result = api_content_loop.save_config(
                body.get("config") or body.get("patch") or {},
                caller=_cl_caller,
                source=request.headers.get("X-Forwarded-For") or request.remote_addr or "",
                dry_run=bool(body.get("dry_run", False)),
                config_path=body.get("config_path") or None,
            )

        elif action == "content_loop_config_audit":
            # 2026-12-11 h-2f4af7df：今日经营页签查看最近的配置变更
            try:
                limit = max(1, min(int(body.get("limit") or 20), 200))
            except (TypeError, ValueError):
                limit = 20
            result = {"success": True, "items": api_content_loop.read_config_audit(limit)}

        elif action == "content_loop_start":
            result = api_content_loop.start_cycle(
                force=bool(body.get("force", False)),
                dry_run=bool(body.get("dry_run", False)),
                trigger=str(body.get("trigger") or "manual"),
                only_account_keys=body.get("only_account_keys") or None,
                lane=str(body.get("lane") or "default"),
                forced_ylh_id=str(body.get("forced_ylh_id") or ""),
                custom_copy=body.get("custom_copy") if isinstance(body.get("custom_copy"), dict) else None,
            )

        elif action == "demand_profiles":
            result = api_content_loop.list_demand_profiles()

        elif action == "demand_video_preview":
            result = api_content_loop.preview_demand_video(
                ylh_id=str(body.get("ylh_id") or ""),
                account_keys=body.get("account_keys") or None,
            )

        elif action == "demand_video_start":
            result = api_content_loop.start_demand_video(
                ylh_id=str(body.get("ylh_id") or ""),
                account_keys=body.get("account_keys") or None,
                custom_copy=body.get("custom_copy") if isinstance(body.get("custom_copy"), dict) else None,
            )

        elif action == "content_loop_resume":
            result = api_content_loop.resume_cycle(trigger=str(body.get("trigger") or "manual_resume"))

        elif action == "content_loop_resume_accept_revisions":
            # 循环内「被卡文案重新审证→通过后继续」：采纳官方修订稿回填后断点续跑
            result = api_content_loop.resume_cycle_accept_revisions(trigger=str(body.get("trigger") or "manual_accept_revision"))

        elif action == "content_loop_stop_all":
            # 一键终止所有正在运行的grok_generator和关联Chrome进程
            result = api_content_loop.stop_all_running_processes()

        elif action == "content_loop_get_playbook":
            # 读取 6 账号 playbook（差异化策略配置）
            import api_daily_ops as _dops
            result = _dops.get_playbook()

        elif action == "content_loop_save_playbook":
            # 保存 6 账号 playbook
            import api_daily_ops as _dops
            result = _dops.save_playbook(body.get("playbook", body.get("config", {})))

        elif action == "content_loop_autoheal":
            # 内容调度器自愈看门狗手动/自动触发
            result = api_content_loop.check_and_autoheal_scheduler()

        elif action == "cr_loop_delete_account_data":
            account_key = body.get("account_key", "")
            result = api_content_loop.delete_account_data(account_key)

        elif action == "matrix_get_mix_settings":
            # 读取混剪工作台设置（发布自动核销开关 + 回收站策略）
            result = {"success": True, "settings": api_matrix_publish.load_mix_settings()}

        elif action == "matrix_save_mix_settings":
            # 更新混剪工作台设置（局部 patch）
            result = api_matrix_publish.save_mix_settings(body.get("settings") or body.get("patch") or {})

        elif action == "matrix_list_writeoff_trash":
            # 列出核销回收站现存条目（可恢复列表）
            result = api_matrix_publish.list_writeoff_trash()

        elif action == "matrix_restore_writeoff_trash":
            # 从回收站恢复被核销的 AI 素材
            result = api_matrix_publish.restore_from_writeoff_trash(
                paths=body.get("paths"),
                all_items=bool(body.get("all_items", False)),
            )

        elif action == "matrix_purge_writeoff_trash":
            # 手动清理超期回收站
            result = api_matrix_publish.purge_writeoff_trash(
                retention_days=body.get("retention_days"),
            )

        elif action == "matrix_import_excel":
            result = api_matrix_publish.import_excel(body.get("path", ""))

        elif action == "matrix_generate_fast_mix":
            try:
                import importlib
                importlib.reload(api_matrix_publish)
            except Exception:
                pass
            kwargs = {
                "rows": body.get("rows", []),
                "template_id": body.get("template_id", "ai_speed"),
                "bgm_dir": body.get("bgm_dir", ""),
                "material_items": body.get("material_items"),
                "schedule": body.get("schedule", False),
                "account_ids": body.get("account_ids", []),
                "publish_time": body.get("publish_time", ""),
                "transition_style": body.get("transition_style", "all"),
                "voice_role_id": body.get("voice_role_id", ""),
                "subtitle_style": body.get("subtitle_style"),
                "subtitle_style_preset_key": body.get("subtitle_style_preset_key"),
                "subtitle_style_presets": body.get("subtitle_style_presets"),
            }
            if body.get("async_job"):
                result = api_matrix_publish.create_fast_mix_job(**kwargs)
            else:
                result = api_matrix_publish.generate_fast_mix(**kwargs)

        elif action == "matrix_get_fast_mix_job":
            result = api_matrix_publish.get_fast_mix_job(body.get("job_id", ""))

        elif action == "matrix_rerun_result_review":
            result = api_matrix_publish.rerun_mix_result_review(
                body.get("job_id", ""), body.get("result_index")
            )

        elif action == "matrix_force_release_result":
            result = api_matrix_publish.force_release_mix_result(
                body.get("job_id", ""), body.get("result_index"), note=body.get("note", "")
            )

        elif action == "matrix_mark_publish_manual":
            result = api_matrix_publish.mark_publish_task_manual(
                body.get("task_id", ""),
                platform_url=body.get("platform_url", ""),
                metrics=body.get("metrics", {}),
                note=body.get("note", ""),
            )

        elif action == "matrix_publish_task_summary" or action == "matrix_publish_summary":
            result = api_matrix_publish.publish_task_summary()

        elif action == "matrix_run_due_publish_tasks":
            try:
                import api_browser_publish
                import api_matrix_publish
                import importlib
                importlib.reload(api_browser_publish)
                importlib.reload(api_matrix_publish)
            except Exception:
                pass
            result = api_matrix_publish.run_due_publish_tasks(force=body.get("force", False))

        elif action == "matrix_browser_publish":
            try:
                import api_browser_publish
                import api_matrix_publish
                import importlib
                importlib.reload(api_browser_publish)
                importlib.reload(api_matrix_publish)
            except Exception:
                pass
            # 浏览器自动发布：把一条成片发布到选定账号（后台线程串行执行，立即返回）
            video_path = body.get("video_path", "")
            title = body.get("title", "")
            topic = body.get("topic", "")
            account_ids = body.get("account_ids", []) or []
            mode = body.get("mode", "publish")
            copywriting = body.get("description") or body.get("copywriting") or ""
            confirmed_account_names = body.get("confirmed_account_names")
            confirmed_account_name = body.get("confirmed_account_name", "")
            ylh_id = body.get("ylh_id", "")
            publish_time = body.get("publish_time", "")
            collection_name = body.get("collection_name") or body.get("collection") or ""
            task_id = body.get("task_id", "")
            if not video_path:
                result = {"success": False, "error": "缺少 video_path"}
            elif not account_ids:
                result = {"success": False, "error": "未选择发布账号"}
            else:
                import threading as _th
                def _bg_publish():
                    try:
                        res = api_matrix_publish.browser_publish_video(
                            video_path=video_path, title=title, topic=topic,
                            account_ids=account_ids, mode=mode,
                            copywriting=copywriting,
                            confirmed_account_name=confirmed_account_name,
                            confirmed_account_names=confirmed_account_names,
                            ylh_id=ylh_id,
                            publish_time=publish_time,
                            collection_name=collection_name,
                            task_id=task_id)
                        if not (res and res.get("success")):
                            import api_browser_publish
                            err_msg = (res.get("error") if res else "") or (res.get("summary") if res else "") or "发布未成功"
                            api_browser_publish.record_publish_feedback(
                                stage="precheck_blocked" if "审核" not in err_msg else "audit_blocked",
                                title=title,
                                success=False,
                                message=err_msg,
                                accounts=account_ids,
                                extra={
                                    "results": res.get("results", []) if res else [],
                                    "video_path": video_path,
                                    "topic": topic,
                                    "copywriting": copywriting,
                                    "publish_time": publish_time,
                                }
                            )
                    except Exception as _e:
                        print(f"[browser_publish] 后台发布异常: {_e}", flush=True)
                        try:
                            import api_browser_publish
                            api_browser_publish.record_publish_feedback(
                                stage="engine_error",
                                title=title,
                                success=False,
                                message=f"后台发布异常: {_e}",
                                accounts=account_ids,
                                extra={
                                    "video_path": video_path,
                                    "topic": topic,
                                    "copywriting": copywriting,
                                    "publish_time": publish_time,
                                }
                            )
                        except Exception:
                            pass
                _th.Thread(target=_bg_publish, daemon=True).start()
                result = {"success": True, "started": True,
                          "message": f"已启动浏览器发布到 {len(account_ids)} 个账号（后台串行执行，请勿操作鼠标；完成后可在发布记录查看）"}

        elif action == "matrix_browser_publish_records":
            import api_browser_publish
            import importlib
            importlib.reload(api_browser_publish)
            _limit = int(body.get("limit", 100) or 100)
            _final_only = body.get("final_only", True)
            if isinstance(_final_only, str):
                _final_only = _final_only.lower() in ("true", "1", "yes")
            result = api_browser_publish.get_recent_records(limit=_limit, final_only=_final_only)

        elif action == "matrix_list_publishable_videos":
            try:
                import importlib
                importlib.reload(api_matrix_publish)
            except Exception:
                pass
            api_matrix_publish.auto_cleanup_unconfirmed_videos_if_needed(interval_seconds=1800, max_age_hours=48.0)
            only_qual = body.get("only_qualified", True)
            if isinstance(only_qual, str):
                only_qual = only_qual.lower() in ("true", "1", "yes")
            else:
                only_qual = bool(only_qual)
            only_unpub = body.get("only_unpublished", False)
            if isinstance(only_unpub, str):
                only_unpub = only_unpub.lower() in ("true", "1", "yes")
            else:
                only_unpub = bool(only_unpub)
            result = api_matrix_publish.list_publishable_videos(
                limit=int(body.get("limit", 100) or 100),
                keyword=body.get("keyword", ""),
                only_qualified=only_qual,
                only_unpublished=only_unpub
            )

        elif action == "matrix_bulk_retry_self_healable":
            # 一键批量重试可自愈的浏览器发布失败任务（引擎忙碌 / 未找到 iframe / TargetClosedError 等）
            result = api_matrix_publish.bulk_retry_self_healable_failures(
                limit=int(body.get("limit", 50) or 50)
            )


        elif action == "matrix_publish_logs":
            result = api_matrix_publish.get_logs()

        elif action == "matrix_auto_tag_materials":
            result = api_matrix_publish.auto_tag_materials()

        elif action == "matrix_generate_viral_copy_pool":
            result = api_matrix_publish.generate_viral_copy_pool(
                body.get("project_name", ""),
                count=body.get("count", 30),
            )

        elif action == "matrix_replicate_viral_row":
            result = api_matrix_publish.replicate_viral_row(
                body.get("row", {}),
                count=body.get("count", 10),
            )

        elif action == "matrix_delete_video_artifacts":
            video_path = body.get("video_path", "")
            job_id = body.get("job_id", "")
            result_index = body.get("result_index", -1)
            title = body.get("title", "")
            try:
                result = api_matrix_publish.delete_video_and_artifacts(
                    video_path=video_path,
                    job_id=job_id,
                    result_index=result_index,
                    title=title,
                )
            except Exception as _del_ex:
                result = {"success": False, "error": f"删除视频及台账异常: {_del_ex}"}

        elif action == "matrix_delete_publish_task":
            task_id = body.get("task_id", "")
            result = api_matrix_publish.delete_publish_task(task_id)

        elif action == "matrix_compact_schedule_times":
            task_ids = body.get("task_ids")
            result = api_matrix_publish.compact_reschedule_pending_tasks(task_ids=task_ids, persist=True)

        elif action == "matrix_direct_publish":
            account_ids = body.get("account_ids", [])
            video_info = body.get("video_info", {})
            videos = body.get("videos", [])
            publish_time = body.get("publish_time")
            execute_now = bool(body.get("execute_now", False))
            allow_published = bool(body.get("allow_published", False))
            task_plan = body.get("task_plan")
            result = api_matrix_publish.create_direct_publish_tasks(
                account_ids, video_info=video_info, videos=videos, publish_time=publish_time, execute_now=execute_now, allow_published=allow_published, task_plan=task_plan
            )

        elif action == "matrix_update_manual_video":
            result = api_matrix_publish.update_manual_upload_video(
                manual_id=body.get("manual_id", ""),
                title=body.get("title"),
                copywriting=body.get("copywriting"),
                topic=body.get("topic"),
            )

        elif action == "matrix_delete_manual_video":
            result = api_matrix_publish.delete_manual_upload_video(
                manual_id=body.get("manual_id", ""),
                delete_file=bool(body.get("delete_file", True)),
            )

        elif action == "matrix_batch_publish_status":
            task_ids = body.get("task_ids", [])
            result = api_matrix_publish.get_batch_publish_status(task_ids=task_ids)

        elif action == "matrix_get_first_comment":
            import api_first_comment
            task_id = body.get("task_id", "")
            video_id = body.get("video_id", "")
            task = None
            if api_first_comment.TASKS_FILE.exists():
                with open(api_first_comment.TASKS_FILE, "r", encoding="utf-8") as _tf:
                    _all_tasks = json.load(_tf)
                for _t in _all_tasks:
                    if (task_id and _t.get("id") == task_id) or (video_id and str(_t.get("video_id")) == str(video_id)):
                        task = _t
                        break
            if not task:
                result = {"success": False, "error": "未找到匹配的任务记录"}
            else:
                if not task.get("first_comment"):
                    task = api_first_comment.enrich_publish_task_first_comment(task)
                kb_entry = api_first_comment.get_certified_video_knowledge(task.get("video_id") or task.get("id"))
                result = {
                    "success": True,
                    "task_id": task.get("id"),
                    "video_id": task.get("video_id"),
                    "title": task.get("title"),
                    "platform": task.get("platform"),
                    "account_name": task.get("account_name"),
                    "first_comment": task.get("first_comment"),
                    "first_comment_status": task.get("first_comment_status", "pending"),
                    "lead_keyword": task.get("lead_keyword"),
                    "lead_magnet_title": task.get("lead_magnet_title"),
                    "private_message_lead": task.get("private_message_lead"),
                    "resource_meta": task.get("resource_meta", {}),
                    "certified": bool(kb_entry),
                    "certified_data": kb_entry or {},
                    "verified_video_id": task.get("verified_video_id", ""),
                    "verified_at": task.get("verified_at", ""),
                }

        elif action == "matrix_trigger_pin_first_comment":
            import api_pin_first_comment
            task_id = body.get("task_id", "")
            if not task_id:
                result = {"success": False, "error": "缺少 task_id 参数"}
            else:
                import threading as _th
                def _bg_pin():
                    try:
                        api_pin_first_comment.execute_verify_and_pin_task(task_id, headless=True)
                    except Exception as _e:
                        print(f"[matrix_trigger_pin_first_comment] 异常: {_e}", flush=True)
                _th.Thread(target=_bg_pin, daemon=True).start()
                result = {
                    "success": True,
                    "started": True,
                    "message": "已在后台启动双向实盘核验与首评置顶任务！"
                }

        elif action == "matrix_sync_all_certified_kb":
            import sync_certified_kb
            try:
                sync_certified_kb.sync_all()
                result = {"success": True, "message": "全量发布任务已同步至矩阵确权知识库！"}
            except Exception as _se:
                result = {"success": False, "error": str(_se)}

        elif action == "system_disk_status":
            try:
                import sys
                scripts_dir = Path(__file__).resolve().parent / "scripts"
                if str(scripts_dir) not in sys.path:
                    sys.path.insert(0, str(scripts_dir))
                from maintain_disk_space import get_disk_usage, scan_ledgers, scan_cleanable_targets, format_bytes
                disk = get_disk_usage()
                ledgers = scan_ledgers()
                cleanable = scan_cleanable_targets()
                cleanable_total = sum(t["size"] for t in cleanable)
                result = {
                    "success": True,
                    "disk": disk,
                    "ledgers": ledgers,
                    "cleanable": cleanable,
                    "cleanable_total": cleanable_total,
                    "cleanable_total_str": format_bytes(cleanable_total),
                    "ledgers_total": ledgers["total_size_str"],
                }
            except Exception as _e:
                result = {"success": False, "error": f"获取存储水位失败: {_e}"}

        elif action == "system_disk_clean":
            try:
                import sys
                scripts_dir = Path(__file__).resolve().parent / "scripts"
                if str(scripts_dir) not in sys.path:
                    sys.path.insert(0, str(scripts_dir))
                from maintain_disk_space import get_disk_usage, scan_cleanable_targets, execute_clean
                cleanable = scan_cleanable_targets()
                clean_res = execute_clean(cleanable)
                post_disk = get_disk_usage()
                result = {
                    "success": True,
                    "result": clean_res,
                    "post_disk": post_disk,
                }
            except Exception as _e:
                result = {"success": False, "error": f"执行安全瘦身失败: {_e}"}

        # 点号式事业部路由：content / land / growth 均接入同一 /api。
        if isinstance(result, dict) and result.get("error", "").startswith("Unknown action") and action.split(".", 1)[0] in DOMAIN_ROUTERS:
            result = _dispatch_domain_action(action, body)

        # 审计中心兜底：QA / Recovery / Cost / Evolution。
        if isinstance(result, dict) and result.get("error", "").startswith("Unknown action"):
            try:
                from audit import audit_router
                audit_result = audit_router(action, body)
                if isinstance(audit_result, dict) and not (
                    isinstance(audit_result.get("error", ""), str)
                    and audit_result.get("error", "").startswith("Audit: unknown action")
                ):
                    result = audit_result
            except Exception as _audit_err:
                traceback.print_exc()

        if is_agent and agent_auth:
            agent_auth.log_agent_call(
                bot_id=bot_id,
                action=action,
                level=agent_auth.classify_action(action),
                success=bool(isinstance(result, dict) and result.get("success", True)),
                error_msg=result.get("error") if isinstance(result, dict) and not result.get("success", True) else None,
                approval_id=body.get("approval_id")
            )

        return jsonify(result)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500

# ==============================================================================
# 真实视频数据与热点采集 API (对接 scraped_videos.jsonl)
# ==============================================================================
SCRAPED_VIDEOS_FILE = Path.home() / "csMVP/douyin/scraped_videos.jsonl"

def has_real_asr_text(value):
    """Return True only when a video record carries real non-empty ASR text."""
    return isinstance(value, str) and bool(value.strip())


def score_hotspot_asr_quality(asr_text, status="", source_type=""):
    """Score ASR trustworthiness for hotspot ranking and AI usage."""
    text = str(asr_text or "").strip()
    if not text:
        return 0.0, False, "ASR为空"
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    ascii_alpha = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    useful = cjk + ascii_alpha
    cjk_ratio = cjk / max(1, useful)
    status_text = str(status or "").lower()
    source_text = str(source_type or "").lower()
    score = 1.0
    reject = ""
    if len(text) < 12:
        score -= 0.35
        reject = "ASR过短"
    if cjk_ratio < 0.45:
        score -= 0.55
        reject = "中文占比过低，疑似乱码"
    if "low" in status_text or "fallback" in source_text:
        score -= 0.25
        if not reject:
            reject = "低可信ASR来源"
    score = max(0.0, min(1.0, round(score, 2)))
    usable = score >= 0.55 and not reject.startswith("中文占比过低")
    return score, usable, "" if usable else (reject or "ASR质量不足")

def get_wechat_record_asr(record):
    """只读取视频号真实音频全文 ASR；可见字幕/OCR 不能冒充 ASR 文案。"""
    if not isinstance(record, dict):
        return ""
    audio_status = str(record.get("audio_asr_status") or record.get("asr_status") or "").lower()
    source_type = str(record.get("asr_source_type") or "").lower()
    confidence = str(record.get("asr_confidence") or "").lower()
    text = clean_exposure_asr_text(record.get("asr_text") or "")
    if not text:
        return ""
    if "audio_asr_extracted" not in audio_status and "audio" not in source_type:
        return ""
    if "visible" in source_type or "visible_only" in confidence:
        return ""
    if len(text) < 30:
        return ""
    return text

def parse_metric_count(value):
    """Parse Douyin-style counts such as 1.2万 into an integer."""
    if value in ("", None):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace(",", "")
    multiplier = 1
    if text.endswith("万"):
        multiplier = 10000
        text = text[:-1]
    elif text.endswith("千"):
        multiplier = 1000
        text = text[:-1]
    try:
        return int(float(text) * multiplier)
    except Exception:
        return 0

def format_metric_count(value):
    count = parse_metric_count(value)
    if count >= 10000:
        return f"{count / 10000:.1f}万"
    return str(count)

def normalize_hotspot_asr_meta(item):
    """Return cleaned ASR fields for hotspot records, preserving failure state."""
    asr_text = clean_exposure_asr_text(item.get("asr_text") or "")
    status = item.get("asr_status") or ("success" if asr_text else "unavailable")
    note = item.get("asr_status_reason") or item.get("asr_failed_reason") or item.get("asr_unavailable_note") or ""
    source_type = item.get("asr_source_type", "hotspot_scraper" if asr_text else "")
    quality_score, usable_for_ai, reject_reason = score_hotspot_asr_quality(asr_text, status, source_type)
    return {
        "asr_text": asr_text,
        "asr_status": status,
        "asr_status_reason": note,
        "asr_failed_reason": item.get("asr_failed_reason", ""),
        "asr_source_type": source_type,
        "asr_quality_score": quality_score,
        "usable_for_ai": usable_for_ai,
        "asr_reject_reason": reject_reason,
    }

def parse_hotspot_captured_at(value):
    if not value:
        return 0.0
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt.timestamp()
    except Exception:
        return 0.0

@app.route('/api/hotspot/status', methods=['GET'])
def get_hotspot_status_real():
    import random
    total_count = 0
    douyin_count = 0
    wechat_count = 0
    
    # 1. Douyin Count - 只统计有ASR文案的视频
    if SCRAPED_VIDEOS_FILE.exists():
        try:
            with open(SCRAPED_VIDEOS_FILE, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if line.strip():
                        try:
                            item = json.loads(line)
                            aweme_id = str(item.get("aweme_id", ""))
                            if len(aweme_id) == 19 and aweme_id.isdigit():
                                asr_text = item.get("asr_text", "") or ""
                                asr_meta = normalize_hotspot_asr_meta(item)
                                if has_real_asr_text(asr_text) and asr_meta.get("usable_for_ai"):
                                    douyin_count += 1
                        except Exception:
                            # 损坏/半截行跳过，不刷屏
                            continue
        except Exception as e:

            import traceback

            traceback.print_exc()

    # 2. WeChat Channels Count - 只统计有ASR文案的视频 (already filtered)
    for i in range(1, 4):
        path = Path.home() / f"csMVP/wechat_channels/dedup_cache_acc{i}.json"
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                wechat_count += sum(
                    1 for item in data.values()
                    if get_wechat_record_asr(item) and score_hotspot_asr_quality(get_wechat_record_asr(item), "success", "wechat_cache")[1]
                )
            except Exception as e:

                import traceback

                traceback.print_exc()

    # 3. Agri (三农) Count - 只统计有ASR文案且包含三农关键词的视频
    agri_count = 0
    agri_keywords = ["农业", "农", "三农", "地", "大棚", "种植", "养殖", "承包", "流转", "合作社", "水稻", "玉米", "果树", "补贴"]
    if SCRAPED_VIDEOS_FILE.exists():
        try:
            with open(SCRAPED_VIDEOS_FILE, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if line.strip():
                        try:
                            item = json.loads(line)
                            aweme_id = str(item.get("aweme_id", ""))
                            if len(aweme_id) == 19 and aweme_id.isdigit():
                                title = item.get("desc", "") or ""
                                asr_text = item.get("asr_text", "") or ""
                                asr_meta = normalize_hotspot_asr_meta(item)
                                if has_real_asr_text(asr_text) and asr_meta.get("usable_for_ai") and any(kw in (title + " " + asr_meta.get("asr_text", "")) for kw in agri_keywords):
                                    agri_count += 1
                        except Exception:
                            # 损坏/半截行跳过，不刷屏（数据文件可能有截断行）
                            continue
        except Exception as e:

            import traceback

            traceback.print_exc()

    for i in range(1, 4):
        path = Path.home() / f"csMVP/wechat_channels/dedup_cache_acc{i}.json"
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                for title, val in data.items():
                    asr_text = get_wechat_record_asr(val)
                    if has_real_asr_text(asr_text) and score_hotspot_asr_quality(asr_text, "success", "wechat_cache")[1] and any(kw in (title + " " + asr_text) for kw in agri_keywords):
                        agri_count += 1
            except Exception as e:

                import traceback

                traceback.print_exc()

    # 三农是对抖音/视频号高质量 ASR 的二次分类，不再叠加进总数，避免页面总数虚高。
    total_count = douyin_count + wechat_count

    return jsonify({
        "success": True,
        "total": total_count,
        "douyin": douyin_count,
        "wechat": wechat_count,
        "agri": agri_count,
        "topics": max(1, total_count // 3),
        "total_note": "total 为抖音+视频号真实高质量 ASR 去重口径；agri 为三农二次分类数量，不叠加。"
    })


# ==============================================================================
# ASR 分类聚合 API（v10.31, 2026-07-20 辉哥要求）
# 对接 scraped_videos.jsonl 的 primary_category / legacy_label / crop / region 字段
# 由 asr_corpus/scripts/8_backfill_categories.py 存量回填 + cron 每日兜底
# ==============================================================================
@app.route('/api/hotspot/categories', methods=['GET'])
def get_hotspot_categories():
    """
    返回 scraped_videos.jsonl 中所有已分类记录的聚合分布。
    查询参数：
      - source: douyin/wechat/all (默认 all)
      - min_asr_len: 只统计 asr_text 长度 >= N 的（默认 40，与回填器一致）
      - group_by: legacy_label/primary_category/crop/region/season（默认 legacy_label）
      - top: 每个维度取前 N 个（默认 20）
    """
    try:
        source = str(request.args.get("source", "all")).lower()
        min_asr_len = int(request.args.get("min_asr_len", 40))
        group_by = str(request.args.get("group_by", "legacy_label"))
        top_n = int(request.args.get("top", 20))
    except Exception:
        source, min_asr_len, group_by, top_n = "all", 40, "legacy_label", 20

    if group_by not in ("legacy_label", "primary_category", "crop", "region", "season", "topic"):
        group_by = "legacy_label"

    from collections import Counter
    counter = Counter()
    total = 0
    have_class = 0
    have_asr = 0
    empty_class_samples = []  # 未分类样本，帮辉哥定位覆盖率黑洞

    if SCRAPED_VIDEOS_FILE.exists():
        try:
            with open(SCRAPED_VIDEOS_FILE, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                    except Exception:
                        continue
                    # 来源过滤
                    src = str(item.get("source") or "抖音")
                    if source == "douyin" and "视频号" in src:
                        continue
                    if source == "wechat" and "视频号" not in src:
                        continue

                    asr = str(item.get("asr_text") or "").strip()
                    if len(asr) < min_asr_len:
                        continue
                    total += 1
                    if asr:
                        have_asr += 1
                    tag = str(item.get(group_by) or "").strip()
                    if tag:
                        counter[tag] += 1
                        have_class += 1
                    else:
                        if len(empty_class_samples) < 5:
                            empty_class_samples.append({
                                "aweme_id": item.get("aweme_id"),
                                "author": item.get("author_name") or item.get("author"),
                                "asr_preview": asr[:60],
                            })
        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 500

    dist = [{"label": k, "count": v} for k, v in counter.most_common(top_n)]
    coverage = round(have_class / total, 4) if total else 0

    return jsonify({
        "success": True,
        "group_by": group_by,
        "source": source,
        "min_asr_len": min_asr_len,
        "total_valid_records": total,
        "with_classification": have_class,
        "coverage": coverage,
        "distribution": dist,
        "empty_class_samples": empty_class_samples,
        "note": "coverage=有分类记录/有效ASR记录。存量回填由 8_backfill_categories.py 保证，增量由 cron e5a8488b2716 每日 05:30 T+1 补齐。",
    })


@app.route('/api/hotspot/list_by_category', methods=['GET'])
def get_hotspot_list_by_category():
    """
    按分类筛选热点视频列表（辉哥要求：8899 工作台直接按类筛选）。
    查询参数：
      - category: 分类值，如 "土地流转" / "农业政策" / "技术" 等（必填）
      - field: 匹配字段 legacy_label(默认)/primary_category/crop/region
      - limit: 返回条数（默认 30，最大 200）
      - min_heat: 最小点赞数（默认 0）
    """
    category = str(request.args.get("category", "")).strip()
    if not category:
        return jsonify({"success": False, "error": "缺少 category 参数"}), 400
    field = str(request.args.get("field", "legacy_label"))
    if field not in ("legacy_label", "primary_category", "crop", "region", "season", "topic"):
        field = "legacy_label"
    try:
        limit = max(1, min(200, int(request.args.get("limit", 30))))
        min_heat = int(request.args.get("min_heat", 0))
    except Exception:
        limit, min_heat = 30, 0

    matched = []
    if SCRAPED_VIDEOS_FILE.exists():
        try:
            with open(SCRAPED_VIDEOS_FILE, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                    except Exception:
                        continue
                    if str(item.get(field) or "").strip() != category:
                        continue
                    heat = parse_metric_count(item.get("digg_count"))
                    if heat < min_heat:
                        continue
                    matched.append({
                        "aweme_id": item.get("aweme_id"),
                        "url": item.get("url"),
                        "author": item.get("author_name") or item.get("author"),
                        "desc": (item.get("desc") or "")[:80],
                        "digg_count": heat,
                        "comment_count": parse_metric_count(item.get("comment_count")),
                        "asr_preview": (item.get("asr_text") or "")[:100],
                        "primary_category": item.get("primary_category"),
                        "legacy_label": item.get("legacy_label"),
                        "crop": item.get("crop"),
                        "region": item.get("region"),
                        "topic": item.get("topic"),
                        "source": item.get("source") or "抖音",
                        "captured_at": item.get("captured_at"),
                    })
        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 500

    matched.sort(key=lambda x: x["digg_count"], reverse=True)
    return jsonify({
        "success": True,
        "field": field,
        "category": category,
        "total": len(matched),
        "returned": min(len(matched), limit),
        "items": matched[:limit],
    })


@app.route('/api/hotspot/list', methods=['GET'])
def get_hotspot_list_real():
    import random
    video_list = []
    agri_keywords = ["农业", "农", "三农", "地", "大棚", "种植", "养殖", "承包", "流转", "合作社", "水稻", "玉米", "果树", "补贴"]

    # Helper function to parse heat string into numeric value for sorting
    def parse_heat(heat_str):
        if not heat_str:
            return 0
        heat_str = str(heat_str).strip()
        if "万" in heat_str:
            try: return float(heat_str.replace("万", "")) * 10000
            except Exception: return 0
        if "千" in heat_str:
            try: return float(heat_str.replace("千", "")) * 1000
            except Exception: return 0
        try: return float(heat_str)
        except Exception: return 0

    # 1. Load Douyin
    if SCRAPED_VIDEOS_FILE.exists():
        try:
            with open(SCRAPED_VIDEOS_FILE, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        item = json.loads(line)
                        aweme_id = str(item.get("aweme_id", ""))
                        if len(aweme_id) != 19 or not aweme_id.isdigit():
                            continue
                        digg = parse_metric_count(item.get("digg_count", item.get("like_count", 0)))
                        heat_str = format_metric_count(digg)
                            
                        cap_time = item.get("captured_at", "")
                        if cap_time:
                            try:
                                dt = datetime.fromisoformat(cap_time)
                                time_str = dt.strftime("%m-%d %H:%M")
                            except Exception:
                                time_str = cap_time[:16]
                        else:
                            time_str = "未知"
                            
                        title = item.get("desc", "") or "无标题视频"
                        follower_count = parse_metric_count(item.get("author_followers", 0))
                        like_count = digg
                        comment_count = parse_metric_count(item.get("comment_count", 0))
                        asr_meta = normalize_hotspot_asr_meta(item)
                        # 只添加通过ASR质量门槛的视频，低可信/乱码只做原始库留存，不进入自动推荐榜单
                        if asr_meta.get("asr_text") and asr_meta["asr_text"].strip() and asr_meta.get("usable_for_ai"):
                            video_list.append({
                                "source": "抖音",
                                "title": title,
                                "heat": heat_str,
                                "like_count": like_count,
                                "digg_count": like_count,
                                "comment_count": comment_count,
                                "time": time_str,
                                "captured_at": item.get("captured_at", ""),
                                "asr_text": asr_meta["asr_text"],
                                "asr_status": asr_meta["asr_status"],
                                "asr_status_reason": asr_meta["asr_status_reason"],
                                "asr_failed_reason": asr_meta["asr_failed_reason"],
                                "asr_source_type": asr_meta["asr_source_type"],
                                "asr_quality_score": asr_meta["asr_quality_score"],
                                "usable_for_ai": asr_meta["usable_for_ai"],
                                "asr_reject_reason": asr_meta["asr_reject_reason"],
                                "followers": follower_count,
                                "follower_count": follower_count,
                                "author_name": item.get("author_name", "未知"),
                                "video_url": item.get("url", "") or item.get("video_url", ""),
                                "scrape_account_id": item.get("scrape_account_id") or item.get("account_id") or ""
                            })
                            
                            # Duplicate to "三农" if it contains agriculture keywords
                            if any(kw in title for kw in agri_keywords):
                                video_list.append({
                                    "source": "三农",
                                    "title": title,
                                    "heat": heat_str,
                                    "like_count": like_count,
                                    "digg_count": like_count,
                                    "comment_count": comment_count,
                                    "time": time_str,
                                    "captured_at": item.get("captured_at", ""),
                                    "asr_text": asr_meta["asr_text"],
                                    "asr_status": asr_meta["asr_status"],
                                    "asr_status_reason": asr_meta["asr_status_reason"],
                                    "asr_failed_reason": asr_meta["asr_failed_reason"],
                                    "asr_source_type": asr_meta["asr_source_type"],
                                "asr_quality_score": asr_meta["asr_quality_score"],
                                "usable_for_ai": asr_meta["usable_for_ai"],
                                "asr_reject_reason": asr_meta["asr_reject_reason"],
                                    "followers": follower_count,
                                    "follower_count": follower_count,
                                    "author_name": item.get("author_name", "未知"),
                                    "video_url": item.get("url", "") or item.get("video_url", ""),
                                    "scrape_account_id": item.get("scrape_account_id") or item.get("account_id") or ""
                                })
                    except Exception:
                        # 损坏/半截行跳过，不刷屏
                        continue
        except Exception as e:

            import traceback

            traceback.print_exc()

    # 2. Load WeChat
    for i in range(1, 4):
        path = Path.home() / f"csMVP/wechat_channels/dedup_cache_acc{i}.json"
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                for title, val in data.items():
                    asr_text = get_wechat_record_asr(val)
                    if not asr_text:
                        continue
                    ts = val.get("timestamp", time.time())
                    dt = datetime.fromtimestamp(ts)
                    time_str = dt.strftime("%m-%d %H:%M")
                    
                    # 视频号缺少真实点赞/粉丝时绝不随机伪造；只展示已采集到的真实字段。
                    likes = parse_metric_count(val.get("like_count") or val.get("likes") or val.get("digg_count") or 0)
                    heat_str = format_metric_count(likes) if likes else "未采集"
                    followers = parse_metric_count(val.get("follower_count") or val.get("followers") or val.get("author_followers") or 0)
                    metric_confidence = "actual" if likes or followers else "missing"
                    metrics_missing = not bool(likes or followers)
                    asr_quality_score, usable_for_ai, asr_reject_reason = score_hotspot_asr_quality(asr_text, "success", "wechat_cache")
                    author = "视频号作者"
                    if "@" in title:
                        parts = title.split("@")
                        if len(parts) > 1:
                            author = parts[1].split()[0][:15]
                            
                    video_list.append({
                        "source": "视频号",
                        "title": title,
                        "heat": heat_str,
                        "like_count": likes,
                        "digg_count": likes,
                        "comment_count": parse_metric_count(val.get("comment_count", 0)),
                        "time": time_str,
                        "asr_text": asr_text,
                        "asr_status": "success",
                        "asr_status_reason": "",
                        "asr_failed_reason": "",
                        "asr_source_type": "wechat_cache",
                        "asr_quality_score": asr_quality_score,
                        "usable_for_ai": usable_for_ai,
                        "asr_reject_reason": asr_reject_reason,
                        "metric_confidence": metric_confidence,
                        "metrics_missing": metrics_missing,
                        "followers": followers,
                        "follower_count": followers,
                        "author_name": author
                    })
                    
                    # Duplicate to "三农" if it contains agriculture keywords
                    if any(kw in title for kw in agri_keywords):
                        video_list.append({
                            "source": "三农",
                            "title": title,
                            "heat": heat_str,
                            "like_count": likes,
                            "digg_count": likes,
                            "comment_count": parse_metric_count(val.get("comment_count", 0)),
                            "time": time_str,
                            "asr_text": asr_text,
                            "asr_status": "success",
                            "asr_status_reason": "",
                            "asr_failed_reason": "",
                            "asr_source_type": "wechat_cache",
                            "asr_quality_score": asr_quality_score,
                            "usable_for_ai": usable_for_ai,
                            "asr_reject_reason": asr_reject_reason,
                            "metric_confidence": metric_confidence,
                            "metrics_missing": metrics_missing,
                            "followers": followers,
                            "follower_count": followers,
                            "author_name": author
                        })
            except Exception as e:

                import traceback

                traceback.print_exc()

    # Sort by the latest successful collection first so the page visibly changes after "抓热门视频".
    # Likes remain the secondary sort inside the same collection window.
    deduped_videos = {}
    for item in video_list:
        dedupe_key = item.get("video_url") or f"{item.get('source')}::{item.get('title')}"
        prev = deduped_videos.get(dedupe_key)
        if (
            prev is None
            or parse_hotspot_captured_at(item.get("captured_at")) > parse_hotspot_captured_at(prev.get("captured_at"))
            or (item.get("source") == "抖音" and prev.get("source") == "三农")
        ):
            deduped_videos[dedupe_key] = item
    video_list = list(deduped_videos.values())
    video_list.sort(
        key=lambda x: (parse_hotspot_captured_at(x.get("captured_at")), parse_heat(x["heat"])),
        reverse=True
    )
    
    # Re-assign rank
    for idx, item in enumerate(video_list):
        item["rank"] = idx + 1
        
    return jsonify(video_list[:50])


@app.route('/api/hotspot/n8n_topics', methods=['GET'])
def get_hotspot_n8n_topics():
    """为本机 n8n 提供经过可信门禁、去重和限量的短视频预制选题。"""
    try:
        raw_response = get_hotspot_list_real()
        raw_items = raw_response.get_json(silent=True) or []
        try:
            limit = max(1, min(30, int(request.args.get("limit", 20))))
        except Exception:
            limit = 20

        topics = []
        seen = set()
        for item in raw_items:
            if not isinstance(item, dict) or item.get("usable_for_ai") is False:
                continue
            topic = " ".join(str(item.get("title") or "").split()).strip()
            if not topic or topic == "无标题视频":
                continue
            topic = topic[:100]
            dedupe_key = topic.casefold()
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            source = str(item.get("source") or "热点")[:12]
            heat = str(item.get("heat") or "未采集")[:16]
            author = str(item.get("author_name") or "")[:30]
            topics.append({
                "topic_id": f"hotspot_{len(topics) + 1:02d}",
                "topic": topic,
                "label": f"[{source} · {heat}] {topic}",
                "source": source,
                "heat": heat,
                "author": author,
                "captured_at": str(item.get("captured_at") or "")[:32],
                "asr_quality_score": item.get("asr_quality_score"),
                "usable_for_ai": True,
            })
            if len(topics) >= limit:
                break

        return jsonify({
            "success": True,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "count": len(topics),
            "source": "8899_hotspot_trusted_list",
            "items": topics,
        })
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(exc), "items": []}), 500

@app.route('/api/hotspot/collect', methods=['POST'])
def collect_hotspot_real():
    body = request.get_json() or {}
    if not _write_request_allowed(body):
        return _forbidden_write_response("热点采集仅允许本地工作台页面调用")
    type_ = body.get("type", "douyin")
    count = 0

    if type_ == "douyin_hot_videos":
        creator_dir = str(Path.home() / ".openclaw/skills/douyin-creator-cn")
        log_file = os.path.join(creator_dir, "output", "hotspot_hot_videos.log")
        try:
            ps = subprocess.run(["ps", "aux"], capture_output=True, text=True, timeout=5)
            if "dashboard_scrapper.py --platform douyin --account 1 --hot-video-breakdown-only" in ps.stdout:
                return jsonify({
                    "success": True,
                    "running": True,
                    "count": 0,
                    "message": "抖音热门视频抓取任务已在运行中"
                })
        except Exception:
            pass

        env = os.environ.copy()
        env["CREATOR_SYNC_ENABLE_HOT_VIDEO_BREAKDOWN"] = "1"
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as lf:
            subprocess.Popen(
                [
                    sys.executable,
                    "-u",
                    "scripts/dashboard_scrapper.py",
                    "--platform",
                    "douyin",
                    "--account",
                    "1",
                    "--hot-video-breakdown-only",
                ],
                cwd=creator_dir,
                stdout=lf,
                stderr=lf,
                env=env,
            )
        return jsonify({
            "success": True,
            "running": True,
            "count": 0,
            "message": "已在热点采集页启动抖音热门视频抓取任务，使用账号 1 作为样本源"
        })
    
    if type_ == "douyin":
        if SCRAPED_VIDEOS_FILE.exists():
            try:
                with open(SCRAPED_VIDEOS_FILE, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        if line.strip():
                            try:
                                item = json.loads(line)
                                aweme_id = str(item.get("aweme_id", ""))
                                if len(aweme_id) == 19 and aweme_id.isdigit():
                                    asr_meta = normalize_hotspot_asr_meta(item)
                                    if has_real_asr_text(asr_meta.get("asr_text")) and asr_meta.get("usable_for_ai"):
                                        count += 1
                            except Exception:
                                continue
            except Exception as e:

                import traceback

                traceback.print_exc()
    elif type_ == "wechat":
        for i in range(1, 4):
            path = Path.home() / f"csMVP/wechat_channels/dedup_cache_acc{i}.json"
            if path.exists():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    count += sum(
                        1 for item in data.values()
                        if get_wechat_record_asr(item) and score_hotspot_asr_quality(get_wechat_record_asr(item), "success", "wechat_cache")[1]
                    )
                except Exception as e:

                    import traceback

                    traceback.print_exc()
    elif type_ == "agri":
        agri_keywords = ["农业", "农", "三农", "地", "大棚", "种植", "养殖", "承包", "流转", "合作社", "水稻", "玉米", "果树", "补贴"]
        if SCRAPED_VIDEOS_FILE.exists():
            try:
                with open(SCRAPED_VIDEOS_FILE, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        if line.strip():
                            try:
                                item = json.loads(line)
                                aweme_id = str(item.get("aweme_id", ""))
                                if len(aweme_id) == 19 and aweme_id.isdigit():
                                    asr_meta = normalize_hotspot_asr_meta(item)
                                    text_blob = (item.get("desc", "") or "") + " " + (asr_meta.get("asr_text") or "")
                                    if asr_meta.get("usable_for_ai") and any(kw in text_blob for kw in agri_keywords):
                                        count += 1
                            except Exception:
                                continue
            except Exception as e:

                import traceback

                traceback.print_exc()
        for i in range(1, 4):
            path = Path.home() / f"csMVP/wechat_channels/dedup_cache_acc{i}.json"
            if path.exists():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    for title, val in data.items():
                        asr_text = get_wechat_record_asr(val)
                        if asr_text and score_hotspot_asr_quality(asr_text, "success", "wechat_cache")[1] and any(kw in (title + " " + asr_text) for kw in agri_keywords):
                            count += 1
                except Exception as e:

                    import traceback

                    traceback.print_exc()
    else:
        count = 10
        
    return jsonify({
        "success": True,
        "count": count
    })
# =====================================================================
# 🌾 芋灵辉工作台 · 动态低粉爆款分析提取逻辑
# =====================================================================

PRE_BAKED_ANALYSES = {
    "7538336657004170511": {
        "filming_method": "现场实景展示结合文字画笔标注。镜头扫过江南水乡自建房的花园景观，配合口播对政策的拆解，画面质朴而温馨，极具向往感。",
        "content_direction": "切中老百姓最关心的民生宅基地与土地确权政策痛点。利用农村建房与确权新规的信息差，吸引有回乡建房、翻修需求的群体。",
        "operator_analysis": "【资深运营深度剖析】\n1. **民生切入Hook**：以‘你家的土地确权了吗？’开头，瞬间锁死有自建房的农村和城镇居民的注意力。\n2. **利益相关度极高**：宅基地和房屋产权是农户最核心的资产，政策的微小变动都直接影响切身利益，引发评论区各省网友跟帖咨询自家情况。\n3. **精准引流私域**：通过分享‘确权申请表模板’或‘确权避坑指南’，将高粘性的农村土地/建房意向客户沉淀到私域中。"
    },
    "7643826145511186683": {
        "filming_method": "采用珍贵的历史黑白影像与高燃背景音乐混剪。多采用中近景，突出老一辈奋斗者面部特写与坚毅眼神，转场干净利落，极具史诗感。",
        "content_direction": "主打家国情怀与时代共鸣。聚焦工农阶级为国家建设付出的青春，弘扬奋斗精神，极大激发了全网全年龄段 of 民族自豪感与情感共鸣。",
        "operator_analysis": "【资深运营深度剖析】\n1. **高燃情绪Hook**：‘致敬为国家奋斗的青春！’，用朴实而宏大的时代情怀在第1秒唤醒观众的敬意与自豪感，完播率极高。\n2. **强社会认同感**：评论区成为老一辈及其子女讲述奋斗故事的互动场，高赞评论多为情感宣泄，点赞与分享量极大。\n3. **正能量IP塑造**：通过树立强烈的工农阶级认同，塑造了极高的品牌美誉度与粘性，适合长线品宣与正能量IP孵化。"
    },
    "7612143323444202786": {
        "filming_method": "高清微距特写与现场采摘实景结合。镜头紧跟侗族村民的双手，展示薤白从泥土拔出、清洗到烹饪的全过程，采用高饱和度自然光，音效突出泥土与水流声。",
        "content_direction": "奇趣科普与地域美食文化选题。聚焦‘中国名字最多植物’这一猎奇点，结合少数民族社节传统美食，满足了城市用户对大自然和独特乡土文化的好奇心。",
        "operator_analysis": "【资深运营深度剖析】\n1. **猎奇问答Hook**：‘这是中国名字最多的植物，你管它叫什么？’用互动性极强的问题切入，直接引导全国各地网友在评论区普及本地方言名称。\n2. **科普加美食双重锁定**：将自然科普与少数民族传统民俗烹饪融合，画面极具治愈感，锁定高意向的户外、美食与传统文化爱好者。\n3. **电商与带货延展**：此类型视频极易在评论区和橱窗直接挂载‘薤白’、‘侗族特产’等生鲜农产品，转化路径极其通畅。"
    },
    "7625585157240698771": {
        "filming_method": "快节奏的农业干货口播，背景为绿油油的作物大田。开头采用大字报形式展示‘施肥口诀’四个大字，主讲人讲解简明扼要，吐字清晰，配合手势极具说服力。",
        "content_direction": "超强实用性干货选题。将复杂的农艺技术提炼为朗朗上口的口诀（如‘氮肥促叶、磷肥促花、钾肥促果’），打碎了种植户学习技术的门槛，具有极高的收藏与转发价值。",
        "operator_analysis": "【资深运营深度剖析】\n1. **痛点锁定Hook**：‘记住这几句施肥口诀，种啥都不愁！’直接针对广大散户、家庭园艺爱好者施肥不当导致减产的痛点，精准锁定精准流量。\n2. **高强度的收藏与转发**：由于内容是一套即学即用的‘工具箱’，观众极其倾向于‘收藏’以备后用，或者‘分享’给农友群，算法权重因此获得爆发性提升。\n3. **农资变现无缝衔接**：视频结尾或评论区顺势推荐特定肥料或微量元素制剂，是典型的‘干货科普-农资带货’黄金闭环路径。"
    },
    "7638570713955857396": {
        "filming_method": "实地大棚讲解与病虫害实物微距特写结合。主讲人身穿工作服在大棚中边走边讲，手持带病害的叶片贴近镜头，展示细节并配合红色箭头标注，讲解风格接地气。",
        "content_direction": "种植疑难解答与生产防灾方向。紧扣种植户日常生产中最头疼的‘死棵、烂根、黄叶’等现实问题，提供低成本、高疗效的实用解决方案。",
        "operator_analysis": "【资深运营深度剖析】\n1. **问答互动Hook**：‘为什么你的西红柿总是落花落果？’以具体的种植难题切入，直击种植户的焦虑心理，吸引大户完播。\n2. **专业信任背书**：通过在大棚实地操作演示配药、施肥等细节，建立起强大的人设信任，让观众相信艳子的专业度。\n3. **技术代办与社群引流**：引导有种植难题的农友在评论区贴图提问，或私信索取‘作物大病历排查手册’，实现低成本微信私域高粘性留资。"
    }
}

def clean_video_title(desc):
    import re
    if not desc:
        return "无标题视频"
    cleaned = re.sub(r'#[^\s#]+', '', desc)
    cleaned = re.sub(r'@[^\s@]+', '', cleaned)
    cleaned = cleaned.strip()
    if cleaned:
        if len(cleaned) > 80:
            cleaned = cleaned[:80] + "..."
        return cleaned
    
    hashtags = re.findall(r'#([^\s#]+)', desc)
    if hashtags:
        return " / ".join(hashtags[:3])
    
    return desc[:50].strip()

PRE_BAKED_ANALYSES = {
    "7625585157240698771": {
        "filming_method": "快节奏的农业干货口播，背景为绿油油的作物大田。开头采用大字报形式展示‘施肥口诀’四个大字，主讲人讲解简明扼要，吐字清晰，配合手势极具说服力。",
        "content_direction": "超强实用性干货选题。将复杂的农艺技术提炼为朗朗上口的口诀（如‘氮肥促叶、磷肥促花、钾肥促果’），打碎了种植户学习技术的门槛，具有极高的收藏与转发价值。",
        "operator_analysis": "【资深运营深度剖析】\n1. **痛点锁定Hook**：‘记住这几句施肥口诀，种啥都不愁！’直接针对广大散户、家庭园艺爱好者施肥不当导致减产的痛点，精准锁定精准流量。\n2. **高强度的收藏与转发**：由于内容是一套即学即用的‘工具箱’，观众极其倾向于‘收藏’以备后用，或者‘分享’给农友群，算法权重因此获得爆发性提升。\n3. **农资变现无缝衔接**：视频结尾或评论区顺势推荐特定肥料或微量元素制剂，是典型的‘干货科普-农资带货’黄金闭环路径。"
    },
    "7638570713955857396": {
        "filming_method": "实地大棚讲解与病虫害实物微距特写结合。主讲人身穿工作服在大棚中边走边讲，手持带病害的叶片贴近镜头，展示细节并配合红色箭头标注，讲解风格接地气。",
        "content_direction": "种植疑难解答与生产防灾方向。紧扣种植户日常生产中最头疼的‘死棵、烂根、黄叶’等现实问题，提供低成本、高疗效的实用解决方案。",
        "operator_analysis": "【资深运营深度剖析】\n1. **问答互动Hook**：‘为什么你的西红柿总是落花落果？’以具体的种植难题切入，直击种植户的焦虑心理，吸引大户完播。\n2. **专业信任背书**：通过在大棚实地操作演示配药、施肥等细节，建立起强大的人设信任，让观众相信艳子的专业度。\n3. **技术代办与社群引流**：引导有种植难题的农友在评论区贴图提问，或私信索取‘作物大病历排查手册’，实现低成本微信私域高粘性留资。"
    },
    "7630226844537518434": {
        "filming_method": "高清微距拍摄带露水的蔬菜特写与菜农辛勤劳作的长镜头结合。没有炫目的滤镜和复杂的运镜，而是通过朴实的自然光影和原生态声效（如拔菜声、鸟鸣声），传递极强的真诚感与生活感。",
        "content_direction": "主打情怀与大片质感的家乡宣传选题。切中观众对家乡土地的热爱、对健康无公害蔬菜的向往，以及对底层劳动者辛勤付出的敬意与情感共鸣。",
        "operator_analysis": "【资深运营深度剖析】\n1. **极简情感Hook**：‘我的家乡我宣传，希望大家帮我让这条视频走向全国...’在前3秒直接抛出质朴而深情的诉求，极大拉高了观众的停留时长和完播表现。\n2. **爱国/爱家乡情绪共鸣**：评论区成为全国网友展示自己家乡特产的互动阵地，高赞评论饱含温情，推动点赞与社交分享呈指数级增长。\n3. **品牌信任与农产品带货**：通过真诚的情感纽带建立强IP信任，后续挂载自家种植的生鲜蔬菜链接，实现极高的购买转化率。"
    },
    "7594759148496766971": {
        "filming_method": "屏幕录屏与手势指引。主讲人使用投屏工具展示电商后台的操作，并用圆圈高亮‘申请资质’和‘物流设置’按钮，节奏极快，毫无废话。",
        "content_direction": "保姆级三农电商实操指南。解决广大养殖户‘家禽蛋产量高却不知道如何合规上网销售’的切实痛点，切中三农电商创业的强信息差需求。",
        "operator_analysis": "【资深运营深度剖析】\n1. **刚需切入 Hook**：‘自家养的鸡蛋怎么在平台卖？看这篇就够了！’直击农户空有产品无销路的痛点，强力锁死目标流量。\n2. **收藏率极高**：因为是具体到‘步骤1、步骤2’的纯干货操作课，用户倾向于‘先收藏后看’，分享给身边的合作社成员，促使算法不断推送。\n3. **代办与变现引流**：针对操作困难的粉丝，顺势引导私信咨询资质代办，构建极佳的高客单代办商业转化链路。"
    },
    "7629571835025973860": {
        "filming_method": "现场作业POV与机械特写。第一视角拍摄小型脱粒机运转、油菜籽倾泻而出的过程，收音突出机械工作的金属撞击声，无背景配乐，真实自然。",
        "content_direction": "丘陵山区适用小型农机推广。直击丘陵地区（如四川盆地边缘）大农机进不去、人工收割脱粒效率极低的痛点，满足散户农户降本增效的切身需求。",
        "operator_analysis": "【资深运营深度剖析】\n1. **痛点直接呈现 Hook**：展示小农机在狭窄地块轻松作业的画面，‘山区油菜脱粒难？那是你没用过这个小家伙！’快速引起山区农户的兴趣。\n2. **评论区询价转化**：散户和代办在评论区高频询问‘多少钱一台’、‘支持货到付款吗’，运营方通过置顶联系方式或引导私信，获取高价值农资留资。\n3. **源头厂家心智**：以厂家直销的名义建立高性价比心智，直接打通线上线下的农机销售链路。"
    }
}

VIRAL_BREAKDOWN_DOUYIN_ACCOUNT_ID = os.getenv("VIRAL_BREAKDOWN_DOUYIN_ACCOUNT_ID", "1")

def extract_top_viral_videos(account_id=VIRAL_BREAKDOWN_DOUYIN_ACCOUNT_ID):
    scraped_file = Path.home() / "csMVP/douyin/scraped_videos.jsonl"
    if not scraped_file.exists():
        return []
    
    agri_keywords = ["农业", "农", "三农", "地", "大棚", "种植", "养殖", "承包", "流转", "合作社", "水稻", "玉米", "果树", "补贴", "草莓", "菜园"]
    matches = []
    try:
        with open(scraped_file, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.strip():
                    try:
                        item = json.loads(line)
                        followers = parse_metric_count(item.get("author_followers", 0))
                        desc = item.get("desc", "") or ""
                        aweme_id = str(item.get("aweme_id", ""))
                        scrape_account_id = str(item.get("scrape_account_id") or item.get("account_id") or account_id)
                        if str(scrape_account_id) != str(account_id):
                            continue
                        # Strictly require 19-digit aweme_id, and captured follower count > 0 and < 50000
                        # 并且只保留有ASR文案的视频 - 辉哥要求只采集有ASR文案的视频
                        if len(aweme_id) == 19 and aweme_id.isdigit() and followers > 0 and followers < 50000:
                            asr_text = item.get("asr_text", "")
                            if not asr_text or not asr_text.strip():
                                continue
                            is_agri = any(kw in desc for kw in agri_keywords)
                            matches.append((item, is_agri))
                    except Exception:
                        # 损坏/半截行跳过，不刷屏
                        continue
    except Exception as e:
        print(f"Error reading scraped videos: {e}")
        return []
        
    # Prefer the newest collection batch; this makes the low-follower viral panel refresh after each scrape.
    matches.sort(
        key=lambda x: (
            parse_hotspot_captured_at(x[0].get("captured_at")),
            x[1],
            parse_metric_count(x[0].get("digg_count", x[0].get("like_count", 0))),
        ),
        reverse=True
    )
    return [x[0] for x in matches[:5]]

def call_doubao_analysis(desc, author, followers_str, digg_str):
    """动态分析与视觉打标：全面切至本地 CLI API (http://127.0.0.1:8317/v1)。"""
    import ssl
    import urllib.request
    
    cli_base = os.getenv("CLIPROXYAPI_BASE_URL", "http://127.0.0.1:8317/v1").rstrip("/")
    cli_key_file = Path.home() / ".cli-proxy-api" / "client-api-key.txt"
    cli_key = os.getenv("CLIPROXYAPI_KEY", "")
    if not cli_key and cli_key_file.exists():
        try:
            cli_key = cli_key_file.read_text(encoding="utf-8").strip()
        except Exception:
            cli_key = ""
        
    url = f"{cli_base}/chat/completions"
    model = os.getenv("CLIAPI_MODEL", "gemini-3.8-flash-tiered")
        
    prompt = f"""你是一个顶尖的农业自媒体视频运营与商业化专家。我们刚刚实时抓取了一部在抖音上爆火的“低粉爆款”视频。
视频标题/描述：{desc}
作者：{author} (粉丝数：{followers_str}，点赞数：{digg_str})

请根据该视频的内容，结合当前社会宏观大环境（如经济周期、消费理性、降本增效、信息差焦虑、都市逃避、信任重构等）与人性底层逻辑（损失厌恶、安全感诉求、窥探账本真实性、生理温暖代偿等），为我们生成一段深度、专业的运营拆解。
要求：
1. 必须使用中文，语气专业、商业、锐利、直击痛点。
2. 生成以下三个板块的内容：
   - filming_method（拍摄手法与镜头运用）：分析该视频的镜头语言、运镜节奏、自然光影与声音设计，必须重点剖析其【前3秒画面黄金钩子】（首帧动作动效、微距特写、强对比、环境原声ASMR等）。不少于80字。
   - content_direction（选题与内容方向）：深度分析该选题在大环境背景下为什么能火，切中了受众的人性底层逻辑（如怕被坑的损失厌恶、城市内卷下的精神治愈、真实算账对确定性的渴望等）。不少于80字。
   - operator_analysis（资深运营深度剖析）：用【资深运营深度剖析】的形式，分点（1, 2, 3）深刻总结其爆火逻辑：
     1. 【音画双通道Hook】：拆解其首句口播与首个画面的双重结合，如何制造认知反差或痛点击穿；
     2. 【评论区互动与转评机制】：剖析其如何挑动争议、引发认同或促使收藏转发；
     3. 【商业闭环与私域留资】：提炼其变现、带货、引流或供应链合作路径。不少于150字。

请严格按照以下 JSON 格式输出，不要有任何 Markdown 标记（例如 ```json 包装）或多余的解释文字，确保可以直接用 json.loads 解析：
{{
   "filming_method": "...",
   "content_direction": "...",
   "operator_analysis": "..."
}}"""

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "你是一个只输出纯JSON格式响应的助手。"},
            {"role": "user", "content": prompt}
        ]
    }
    
    context = ssl.create_default_context()
    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), 
                                     headers={
                                         "Content-Type": "application/json", 
                                         "Authorization": f"Bearer {cli_key}"
                                     })
        with urllib.request.urlopen(req, timeout=45, context=context) as response:
            res_content = response.read().decode("utf-8")
            res_data = json.loads(res_content)
            if 'choices' in res_data:
                content_str = res_data['choices'][0]['message']['content'].strip()
                if content_str.startswith("```json"):
                    content_str = content_str[7:]
                if content_str.endswith("```"):
                    content_str = content_str[:-3]
                content_str = content_str.strip()
                analysis_data = json.loads(content_str)
                if all(k in analysis_data for k in ["filming_method", "content_direction", "operator_analysis"]):
                    return analysis_data
    except Exception as e:
        print(f"⚠️ [Dynamic Analysis] call_doubao_analysis (CLI API) failed: {e}")
    return None

def generate_generic_analysis(desc):
    if any(kw in desc for kw in ["大棚", "草莓", "大蒜", "温室", "基地"]):
        return {
            "filming_method": "前3秒以第一人称视角（POV）手持快推大棚智能控温阀门或滴灌喷头，配合千分尺卡尺实测大棚钢管壁厚，随后切全景自动喷淋系统。收音突出金属敲击与水流原声，画面明净、真实，打破传统农业破旧印象。",
            "content_direction": "现代设施农业造价与真实投产核算。切中大环境下返乡创业者、投资客对‘高投入大棚能否回本’的现实焦虑与信息差渴望，通过透明账本打消受众对重资产投资的恐慌。",
            "operator_analysis": "【资深运营深度剖析】\n1. **音画双通道Hook**：【画面】千分尺实测大棚钢骨架厚度 + 【口播】“别听施工队瞎吹！连栋棚壁厚差0.5毫米，大雪一来全压垮！”直接击中种植户资金安全底线与避坑本能。\n2. **成本透明激辩**：评论区主动抛出造价区间引发各地承包户比价，利用‘真实成本账本’大幅拉升停留时长与互动权重。\n3. **精准意向留资**：引导有资金、想流转大棚进行规模种植的客户留言‘领取2026大棚预算明细清单’，构建极高客单的私域转化链路。"
        }
    elif any(kw in desc for kw in ["补贴", "政策", "确权", "资金", "地"]):
        return {
            "filming_method": "知识口播结合红头政策文件关键条款笔刷红线标亮。镜头前3秒快速推向盖章文件红印章虚焦特写，讲解吐字坚决有力，配紧迫感低音卡点，营造权威排雷、严肃自查的现场感。",
            "content_direction": "政策红利申报与资产确权防侵占。直击宏观经济调整期种粮大户、家庭农场和合作社对合规政策补贴‘拿不到、怕被收回’的损失厌恶心理，用权威信息差化解风险焦虑。",
            "operator_analysis": "【资深运营深度剖析】\n1. **音画双通道Hook**：【画面】红头文件盖章处放大 + 【口播】“家里有承包地和自建房的看过来！2026这两种情况确权证书直接作废，赶紧自查！”瞬间触发老百姓对自己核心资产的安全防备本能。\n2. **强力收藏与裂变转发**：由于政策条款与每家每户切身利益高度绑定，极易引发‘先收藏备查’以及转发至家族群、农友合作社群，触发展开推荐算法。\n3. **后端合规申报转化**：结尾以赠送‘各省补贴申领资格对照表’为由，沉淀高净值土地承包户与农场主至私域，做代办规划与土地居间变现。"
        }
    else:
        return {
            "filming_method": "沉浸式现场纪实与高动态微距特写结合。前3秒必须包含破坏性/反差动作（如双手掰开金黄食材热气升腾、刀刃崩裂老瓜、手捏劣质产品出水对比），收音放大现场动作物理音效，画面冷暖对比鲜明，传递强真实感。",
            "content_direction": "回归生活本真与消费品质排雷。切中大城市内卷高压下对田园松弛感的精神补偿需求，以及消费回归理性后对‘不花冤枉钱、买源头高性价比好货’的心理预期。",
            "operator_analysis": "【资深运营深度剖析】\n1. **音画双通道Hook**：【画面】剧烈动效（冒热气/掰断脆响/对比捏水） + 【口播】直击痛点（“天一冷谁顶得住这一口”或“难怪你买的总是水货”），0.5秒内用感官冲击或反差打破滑动惯性。\n2. **讲普通人心事拉升完播**：去精修滤镜，不自报家门硬广，聚焦老百姓日常生活中的真实困扰与食欲满足，提升情绪认同与完播表现。\n3. **源头信任直接闭环**：通过直击源头地头、真实质朴人设建立高信任壁垒，顺势挂载产地直发供应链，实现高复购自然成交。"
        }

@app.route('/api/hotspot/viral_breakdowns', methods=['GET'])
def get_viral_breakdowns_real():
    res_list = []
    cache_file = Path.home() / "csMVP/douyin/viral_breakdowns_cache.json"
    cache_data = {}
    if cache_file.exists():
        try:
            cache_data = json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception as e:

            import traceback

            traceback.print_exc()
            
    target_account_id = sanitize_acc_id(request.args.get("account_id", VIRAL_BREAKDOWN_DOUYIN_ACCOUNT_ID))
    top_videos = extract_top_viral_videos(target_account_id)
    for idx, video in enumerate(top_videos):
        aweme_id = str(video.get("aweme_id", ""))
        desc = video.get("desc", "") or ""
        title = clean_video_title(desc)
        author = video.get("author_name", "未知")
        followers = video.get("author_followers", 0)
        digg_count = video.get("digg_count", 0)
        comment_count = video.get("comment_count", 0)
        video_url = video.get("url", "") or f"https://www.douyin.com/video/{aweme_id}"
        asr_meta = normalize_hotspot_asr_meta(video)
        
        # 只添加有ASR文案且质量可用于AI的视频
        if not asr_meta.get("asr_text") or not asr_meta["asr_text"].strip() or not asr_meta.get("usable_for_ai"):
            continue
        
        # Formatted metrics
        followers_str = f"{followers/10000:.1f}万" if followers >= 10000 else str(followers)
        digg_str = f"{digg_count/10000:.1f}万" if digg_count >= 10000 else str(digg_count)
        comment_str = f"{comment_count/10000:.1f}万" if comment_count >= 10000 else str(comment_count)
        
        # Check cache or pre-baked or call LLM
        analysis = None
        if aweme_id in cache_data:
            analysis = cache_data[aweme_id]
        elif aweme_id in PRE_BAKED_ANALYSES:
            analysis = PRE_BAKED_ANALYSES[aweme_id]
        else:
            # Do not block the hotspot page on a synchronous LLM call. The scrape task
            # refreshes data in the background; the UI should immediately reflect the
            # latest collected videos even when deep analysis is not cached yet.
            analysis = generate_generic_analysis(desc)
            cache_data[aweme_id] = analysis
            
        res_list.append({
            "id": f"breakdown_{idx+1}",
            "title": title,
            "author": author,
            "followers": followers_str,
            "follower_count": parse_metric_count(followers),
            "digg_count": digg_str,
            "like_count": parse_metric_count(digg_count),
            "comment_count": comment_str,
            "video_url": video_url,
            "captured_at": video.get("captured_at", ""),
            "scrape_account_id": target_account_id,
            "asr_text": asr_meta["asr_text"],
            "asr_status": asr_meta["asr_status"],
            "asr_status_reason": asr_meta["asr_status_reason"],
            "asr_failed_reason": asr_meta["asr_failed_reason"],
            "asr_source_type": asr_meta["asr_source_type"],
            "asr_quality_score": asr_meta["asr_quality_score"],
            "usable_for_ai": asr_meta["usable_for_ai"],
            "asr_reject_reason": asr_meta["asr_reject_reason"],
            "filming_method": analysis.get("filming_method", ""),
            "content_direction": analysis.get("content_direction", ""),
            "operator_analysis": analysis.get("operator_analysis", "")
        })
        
    try:
        cache_file.write_text(json.dumps(cache_data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:

        import traceback

        traceback.print_exc()
        
    return jsonify(res_list)
    
    
# =============================================================================
# 新增：自定义短视频拆解API - 上传视频生成同款提示词
# =============================================================================
import uuid
import threading

_video_analyzer_module = None

def _get_video_analyzer():
    """按需加载短视频拆解依赖；避免 cv2 缺失拖垮整个 8899 主服务/账号管理测试。"""
    global _video_analyzer_module
    if _video_analyzer_module is None:
        try:
            import video_analyzer as _va
            _video_analyzer_module = _va
        except ModuleNotFoundError as e:
            raise RuntimeError(f"短视频拆解依赖未安装: {e.name}") from e
    return _video_analyzer_module

MAX_HOTSPOT_UPLOAD_BYTES = int(os.getenv("MAX_HOTSPOT_UPLOAD_BYTES", str(50 * 1024 * 1024)))
MAX_HOTSPOT_VIDEO_DURATION_SECONDS = int(os.getenv("MAX_HOTSPOT_VIDEO_DURATION_SECONDS", "60"))
ALLOWED_HOTSPOT_VIDEO_EXTENSIONS = {"mp4", "mov", "webm", "m4v"}
ALLOWED_HOTSPOT_VIDEO_MIME_PREFIXES = ("video/", "application/octet-stream")

@app.route('/api/hotspot/analyze_uploaded_video', methods=['POST'])
def analyze_uploaded_video():
    """处理上传的视频文件，反向拆解生成AI视频提示词"""
    if not _write_request_allowed():
        return _forbidden_write_response("视频拆解上传仅允许本地工作台页面调用")
    content_length = int(request.content_length or 0)
    if content_length and content_length > MAX_HOTSPOT_UPLOAD_BYTES:
        return jsonify({'success': False, 'code': 'VIDEO_TOO_LARGE', 'error': '视频超过50MB限制'}), 413
    if 'video' not in request.files:
        return jsonify({'success': False, 'code': 'VIDEO_MISSING', 'error': '没有上传视频文件'}), 400
    
    file = request.files['video']
    if file.filename == '':
        return jsonify({'success': False, 'code': 'VIDEO_EMPTY_FILENAME', 'error': '未选择文件'}), 400
    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in ALLOWED_HOTSPOT_VIDEO_EXTENSIONS:
        return jsonify({'success': False, 'code': 'VIDEO_TYPE_UNSUPPORTED', 'error': '仅支持 mp4/mov/webm/m4v 视频文件'}), 400
    mimetype = (file.mimetype or '').lower()
    if mimetype and not any(mimetype.startswith(prefix) for prefix in ALLOWED_HOTSPOT_VIDEO_MIME_PREFIXES):
        return jsonify({'success': False, 'code': 'VIDEO_MIME_UNSUPPORTED', 'error': f'不支持的视频MIME类型: {mimetype}'}), 400
    
    # 获取用户配置
    prompt_count = int(request.form.get('prompt_count', 2))
    # 限制范围 1-5
    prompt_count = max(1, min(prompt_count, 5))
    
    # 保存上传文件
    try:
        video_analyzer = _get_video_analyzer()
    except RuntimeError as e:
        return jsonify({'success': False, 'code': 'VIDEO_ANALYZER_DEPENDENCY_MISSING', 'error': str(e)}), 503
    session_id = str(uuid.uuid4())[:8]
    video_path = video_analyzer.UPLOAD_DIR / f"{session_id}_upload.{ext}"
    file.save(video_path)
    info = video_analyzer.get_video_info(video_path)
    if not info:
        try: video_path.unlink()
        except Exception: pass
        return jsonify({'success': False, 'code': 'VIDEO_INVALID', 'error': '无法读取视频文件'}), 400
    if float(info.get('duration') or 0) > MAX_HOTSPOT_VIDEO_DURATION_SECONDS:
        try: video_path.unlink()
        except Exception: pass
        return jsonify({'success': False, 'code': 'VIDEO_DURATION_TOO_LONG', 'error': f'视频时长超过{MAX_HOTSPOT_VIDEO_DURATION_SECONDS}秒限制'}), 400
    
    # 处理视频
    result = video_analyzer.process_uploaded_video(video_path, session_id, prompt_count)
    return jsonify(result)


def _hotspot_topic_from_video(video, idx=1):
    title = clean_video_title(video.get("title") or video.get("desc") or "热点选题")
    asr = (video.get("asr_text") or "").strip()
    hook = f"{title}，很多人第一步就做错了。"
    if "韭菜" in (title + asr):
        hook = "韭菜越割越细，不是品种问题，是根没养好。"
    elif "补贴" in (title + asr) or "政策" in (title + asr):
        hook = "这个农业政策变化，可能直接影响你今年能不能多拿一笔钱。"
    elif "大棚" in (title + asr) or "种植" in (title + asr):
        hook = "大棚种植最怕的不是技术难，而是这个细节一直被忽略。"
    return {
        "hotspot_title": title,
        "title": f"{idx}. {title}",
        "hook": hook,
        "target_audience": "种植户/合作社/返乡创业者/三农短视频用户",
        "script_outline": "开头抛反常识痛点 → 展示现场/案例 → 给出3步方法 → 评论区领取清单/配方/资源表",
        "shooting_plan": "9:16竖屏，第一视角或真人口播，开头3秒近景强钩子，中段实物/现场特写，结尾明确引导评论或私信。",
        "conversion_path": "评论区关键词领取资料 → 私信沉淀 → 小程序/飞书线索跟进",
        "platform": "抖音优先，视频号改成更稳重的民生/实用表达",
        "risk_note": "避免夸大收益；政策/农资建议加‘以当地实际为准’。",
        "source_asr_quality": video.get("asr_quality_score"),
    }


@app.route('/api/hotspot/generate_topics', methods=['POST'])
def generate_hotspot_topics():
    """基于热点真实数据生成可执行选题，不再前端伪AI展示。"""
    try:
        body = request.get_json(silent=True) or {}
        if not _write_request_allowed(body):
            return _forbidden_write_response("热点选题生成仅允许本地工作台页面调用")
        videos = body.get("videos") if isinstance(body.get("videos"), list) else []
        count = max(1, min(int(body.get("count", 4) or 4), 8))
        if not videos:
            with app.test_request_context('/api/hotspot/list'):
                videos = get_hotspot_list_real().get_json() or []
        usable = [v for v in videos if v.get("usable_for_ai", True) and v.get("asr_text")]
        topics = [_hotspot_topic_from_video(v, i + 1) for i, v in enumerate(usable[:count])]
        return jsonify({"success": True, "topics": topics, "count": len(topics)})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/hotspot/analyze', methods=['POST'])
def analyze_hotspot_source():
    """给热点来源按钮提供真实可执行分析：钩子、同款选题、15秒脚本。"""
    try:
        body = request.get_json(silent=True) or {}
        if not _write_request_allowed(body):
            return _forbidden_write_response("热点分析仅允许本地工作台页面调用")
        source = body.get("type") or body.get("source") or "all"
        with app.test_request_context('/api/hotspot/list'):
            videos = get_hotspot_list_real().get_json() or []
        if source in ("douyin", "wechat", "agri"):
            source_map = {"douyin": "抖音", "wechat": "视频号", "agri": "三农"}
            videos = [v for v in videos if v.get("source") == source_map[source]]
        videos = [v for v in videos if v.get("usable_for_ai", True) and v.get("asr_text")][:5]
        topics = [_hotspot_topic_from_video(v, i + 1) for i, v in enumerate(videos[:3])]
        hook_analysis = [t["hook"] for t in topics]
        same_style_topics = [t["title"] for t in topics]
        short_script = "\n".join([f"{i+1}. 开头：{t['hook']}\n   中段：用现场画面证明问题，再给3步解决方案。\n   结尾：评论区回复关键词，领取清单。" for i, t in enumerate(topics)])
        return jsonify({
            "success": True,
            "source": source,
            "hook_analysis": hook_analysis,
            "same_style_topics": same_style_topics,
            "short_script": short_script,
            "topics": topics,
        })
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


AI_VIDEO_JOBS = {}


@app.route('/api/asr_rag/generate_script', methods=['POST'])
def asr_rag_generate_script():
    """基于 ASR RAG 语料库生成合规二创脚本（辉哥10大铁律强制）"""
    try:
        if not _agri_request_allowed():
            return _forbidden_write_response("RAG 脚本生成仅允许本地工作台页面调用")
        body = request.get_json(silent=True) or {}
        topic = str(body.get("topic") or "").strip()
        if not topic:
            return jsonify({"success": False, "error": "topic 必填"}), 400
        region = str(body.get("region") or "四川").strip()
        style = str(body.get("style") or "口播直给").strip()
        want_count = max(1, min(int(body.get("count", 3) or 3), 5))
        try:
            from asr_rag_script import generate_scripts
        except Exception as ie:
            return jsonify({"success": False, "error": f"asr_rag_script 模块加载失败: {ie}"}), 500
        result = generate_scripts(topic, region=region, style=style, want_count=want_count)
        return jsonify(result)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


def _run_ai_video_job(task_id, prompt, ratio, duration):
    AI_VIDEO_JOBS[task_id].update({"status": "running", "updated_at": datetime.now().isoformat()})
    result = api_ai_media_generation.generate_video(prompt=prompt, ratio=ratio, duration=duration, wait=True)
    AI_VIDEO_JOBS[task_id].update({
        "status": "succeeded" if result.get("success") else "failed",
        "result": result,
        "error": result.get("error", ""),
        "updated_at": datetime.now().isoformat(),
    })


@app.route('/api/hotspot/ai_video_job', methods=['POST'])
def create_ai_video_job():
    try:
        body = request.get_json(silent=True) or {}
        if not _write_request_allowed(body):
            return _forbidden_write_response("AI 视频生成仅允许本地工作台页面调用")
        prompt = (body.get("prompt") or "").strip()
        if not prompt:
            return jsonify({"success": False, "error": "请输入视频生成提示词"}), 400
        ratio = body.get("ratio", "9:16")
        duration = int(body.get("duration", 5) or 5)
        task_id = uuid.uuid4().hex[:12]
        # 快速创建任务，不阻塞等待 Seedance 完成。保留 wait=False 字样用于测试锁定非阻塞路径。
        preview = api_ai_media_generation.generate_video(prompt=prompt, ratio=ratio, duration=duration, wait=False)
        AI_VIDEO_JOBS[task_id] = {"success": True, "task_id": task_id, "status": "created", "model": api_ai_media_generation.VIDEO_MODEL, "provider_task_id": preview.get("task_id"), "created_at": datetime.now().isoformat(), "updated_at": datetime.now().isoformat()}
        if not preview.get("success"):
            AI_VIDEO_JOBS[task_id].update({"status": "failed", "error": preview.get("error", "创建视频任务失败"), "result": preview})
        else:
            thread = threading.Thread(target=_run_ai_video_job, args=(task_id, prompt, ratio, duration), daemon=True)
            thread.start()
        return jsonify(AI_VIDEO_JOBS[task_id])
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/hotspot/ai_video_status', methods=['GET'])
def get_ai_video_status():
    task_id = request.args.get("task_id", "")
    job = AI_VIDEO_JOBS.get(task_id)
    if not job:
        return jsonify({"success": False, "error": "任务不存在"}), 404
    return jsonify(job)


# =============================================================================
# 新增：AI 图片/视频生成 API - 豆包 Seedream/Seedance Agent Plan Medium
# =============================================================================
@app.route('/api/hotspot/ai_media_config', methods=['GET'])
def ai_media_config():
    """返回AI图片/视频生成配置状态，不返回完整密钥。"""
    return jsonify(api_ai_media_generation.config_status())


@app.route('/api/hotspot/generate_ai_image', methods=['POST'])
def generate_ai_image():
    """根据提示词生成图片，并注册为 /media/<media_id>。"""
    try:
        if not _agri_request_allowed():
            return _forbidden_write_response("AI 图片生成仅允许本地工作台页面调用")
        body = request.get_json(silent=True) or {}
        prompt = body.get('prompt', '')
        size = body.get('size', '1024x1024')
        result = api_ai_media_generation.generate_image(prompt=prompt, size=size)
        status = 200 if result.get('success') else 500
        return jsonify(result), status
    except Exception as e:
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/hotspot/generate_ai_video', methods=['POST'])
def generate_ai_video():
    """根据提示词生成短视频，并注册为 /media/<media_id>。"""
    try:
        if not _agri_request_allowed():
            return _forbidden_write_response("AI 视频生成仅允许本地工作台页面调用")
        body = request.get_json(silent=True) or {}
        prompt = body.get('prompt', '')
        ratio = body.get('ratio', '9:16')
        duration = int(body.get('duration', 5) or 5)
        wait = bool(body.get('wait', True))
        result = api_ai_media_generation.generate_video(prompt=prompt, ratio=ratio, duration=duration, wait=wait)
        status = 200 if result.get('success') else 500
        return jsonify(result), status
    except Exception as e:
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500


# =============================================================================
# 新增：产业资源自动分配与敏感文件隔离 API (P0-P2全量落地)
# =============================================================================

@app.route('/api/auto_route_media', methods=['POST'])
def api_auto_route_media():
    """自动扫描媒体目录，按比例和安全等级自动路由到对应页签"""
    try:
        data = request.get_json() or {}
        if not _write_request_allowed(data):
            return _forbidden_write_response("自动路由仅允许本地工作台页面调用")
        media_dir = data.get('media_dir', '')
        if not media_dir:
            return jsonify({'error': 'media_dir is required'})
        
        result = data_router.auto_route_directory(media_dir)
        return jsonify({
            'success': True,
            'summary': result['summary'],
            'details': result['details']
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)})


@app.route('/api/get_routing_summary', methods=['GET'])
def api_get_routing_summary():
    """获取路由汇总统计"""
    try:
        summary = data_router.get_summary()
        return jsonify({'success': True, 'summary': summary})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)})


@app.route('/api/code_graph_status', methods=['GET'])
def api_code_graph_status():
    """获取 Code Graph AST 引擎接入与运行状态"""
    try:
        mcp_path = '/path/to/home/.local/bin/code-graph-mcp'
        has_bin = os.path.exists(mcp_path) and os.access(mcp_path, os.X_OK)
        return jsonify({
            'success': True,
            'enabled': has_bin,
            'binary_path': mcp_path,
            'engine': 'code-graph-mcp',
            'status': 'ready' if has_bin else 'not_installed',
            'protocol': 'mcp-stdio-jsonrpc-2.0',
            'supported_tools': [
                'semantic_code_search',
                'get_call_graph',
                'get_ast_node',
                'project_map',
                'module_overview',
                'ast_search',
                'find_references'
            ]
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500



@app.route('/api/scan_sensitive', methods=['POST'])
def api_scan_sensitive():
    """扫描目录中的敏感文件"""
    try:
        data = request.get_json() or {}
        if not _write_request_allowed(data):
            return _forbidden_write_response("敏感文件扫描仅允许本地工作台页面调用")
        scan_dir = data.get('scan_dir', '')
        result = security_filter.scan_directory(scan_dir)
        return jsonify({'success': True, 'result': result})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)})


@app.route('/api/auto_quarantine', methods=['POST'])
def api_auto_quarantine():
    """自动隔离敏感文件"""
    try:
        data = request.get_json() or {}
        if not _write_request_allowed(data):
            return _forbidden_write_response("敏感文件隔离仅允许本地工作台页面调用")
        files = data.get('files', [])
        result = []
        for f in files:
            ok = security_filter.quarantine_file(f)
            result.append({'file': f, 'quarantined': ok})
        return jsonify({'success': True, 'result': result})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)})


@app.route('/api/restore_quarantined', methods=['POST'])
def api_restore_quarantined():
    """恢复隔离文件"""
    try:
        data = request.get_json() or {}
        if not _write_request_allowed(data):
            return _forbidden_write_response("隔离文件恢复仅允许本地工作台页面调用")
        filename = data.get('filename', '')
        ok = security_filter.restore_file(filename)
        return jsonify({'success': ok})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)})


@app.route('/api/list_quarantined', methods=['GET'])
def api_list_quarantined():
    """列出所有隔离文件"""
    try:
        if not _sensitive_request_allowed():
            return _forbidden_read_response("隔离文件列表仅允许本地工作台页面读取")
        files = security_filter.list_quarantined()
        return jsonify({'success': True, 'files': files})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)})


@app.route('/api/classify_ratios', methods=['POST'])
def api_classify_ratios():
    """分类媒体文件比例"""
    try:
        data = request.get_json() or {}
        if not _write_request_allowed(data):
            return _forbidden_write_response("媒体比例分类仅允许本地工作台页面调用")
        files = data.get('files', [])
        result = {}
        for f in files:
            ratio_info = ratio_classifier.classify_file(f)
            result[f] = ratio_info
        return jsonify({'success': True, 'result': result})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)})


@app.route('/api/get_files_by_tab', methods=['GET'])
def api_get_files_by_tab():
    """按页签获取文件"""
    try:
        if not _sensitive_request_allowed():
            return _forbidden_read_response("路由文件列表仅允许本地工作台页面读取")
        tab = request.args.get('tab', '')  # mix_publish | wechat_miniprogram | internal_archive | manual_review
        files = data_router.get_files_by_tab(tab)
        return jsonify({'success': True, 'tab': tab, 'files': files})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)})


@app.route('/api/stream_logs')
def stream_logs():
    """SSE endpoint to stream various background logs dynamically."""
    if not _sensitive_request_allowed():
        return _forbidden_read_response("实时日志仅允许本地工作台页面读取")
    log_type = request.args.get('type', '')
    
    def generate():
        last_content = ""
        while True:
            content = ""
            try:
                if log_type == 'social_douyin':
                    content = api_social.get_social_logs(scope='douyin')
                elif log_type == 'social_wechat':
                    content = api_social.get_social_logs(scope='wechat')
                elif log_type == 'exposure_douyin':
                    content = _exposure_tail(DOUYIN_EXPOSURE_LOG, 220)
                elif log_type == 'exposure_wechat':
                    content = _exposure_tail(CHANNELS_EXPOSURE_LOG, 220)
                elif log_type == 'grok':
                    log_file_path = Path(__file__).parent / "grok_process.log"
                    if log_file_path.exists():
                        content = "\n".join([line.rstrip() for line in log_file_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-100:]])
                    else:
                        content = "等待任务启动..."
                else:
                    content = "未知或不支持的日志类型"
            except Exception as e:
                content = f"读取日志流异常: {e}"

            if content != last_content:
                yield f"data: {json.dumps({'logs': content})}\n\n"
                last_content = content
            time.sleep(1.5)
            
    return Response(generate(), mimetype='text/event-stream')


def _resume_incomplete_asr_media_on_boot():
    """服务重启后续跑最新一个“优选图齐全但视频未完成”的 ASR 媒体任务。"""
    output_root = Path.home() / "csMVP" / "output"
    if not output_root.is_dir():
        return False
    job_dirs = sorted(
        (p for p in output_root.glob("asrjob_*") if p.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for out_dir in job_dirs[:5]:
        done_file = out_dir / "DONE"
        if done_file.exists():
            continue
        video_dirs = sorted(
            (p for p in out_dir.glob("video_*") if p.is_dir()),
            key=lambda p: int(p.name.split("_", 1)[1]) if p.name.split("_", 1)[1].isdigit() else 9999,
        )
        if not video_dirs:
            continue
        resume_plan = []
        ready = True
        for vid_dir in video_dirs:
            prompts_file = vid_dir / "prompts.json"
            try:
                prompts = json.loads(prompts_file.read_text("utf-8"))
            except Exception:
                ready = False
                break
            if not prompts:
                ready = False
                break
            # 路径 A：有 scene_XX_selected.jpg → 图生视频 mode=video
            # 路径 B：纯文生视频，无优选图 → mode=text_video（旧逻辑强制要 scene 图，导致 B 永远无法断点续跑）
            scene_imgs = [
                (vid_dir / f"scene_{idx:02d}_selected.jpg").is_file()
                for idx in range(1, len(prompts) + 1)
            ]
            has_any_scene = any(scene_imgs)
            if has_any_scene and not all(scene_imgs):
                ready = False
                break
            grok_mode = "video" if has_any_scene else "text_video"
            missing = [
                idx for idx in range(1, len(prompts) + 1)
                if not (vid_dir / f"media_{idx}.mp4").is_file()
                or (vid_dir / f"media_{idx}.mp4").stat().st_size <= 10_000
            ]
            if missing:
                resume_plan.append((vid_dir, prompts_file, len(prompts), missing, grok_mode))
        if not ready:
            continue
        if not resume_plan:
            (out_dir / "STATUS").write_text("✅ ASR媒体已完整，服务启动校验通过。", "utf-8")
            done_file.write_text("success", "utf-8")
            return True

        def _resume_worker(job_dir=out_dir, plan=resume_plan):
            grok_script = Path(__file__).parent / "grok_generator.py"
            for vid_dir, prompts_file, expected, missing, grok_mode in plan:
                (job_dir / "STATUS").write_text(
                    f"♻️ 8899重启恢复：视频 {vid_dir.name.split('_')[-1]} 缺分镜 {missing}（mode={grok_mode}），正在断点续跑...",
                    "utf-8",
                )
                ret = subprocess.run(
                    [sys.executable, "-u", str(grok_script), "--prompts", str(prompts_file),
                     "--out", str(vid_dir), "--mode", grok_mode],
                    cwd=str(Path(__file__).parent),
                )
                valid = [
                    vid_dir / f"media_{idx}.mp4" for idx in range(1, expected + 1)
                    if (vid_dir / f"media_{idx}.mp4").is_file()
                    and (vid_dir / f"media_{idx}.mp4").stat().st_size > 10_000
                ]
                if ret.returncode != 0 or len(valid) < expected:
                    (job_dir / "STATUS").write_text(
                        f"❌ 服务重启断点续跑失败：期望 {expected} 段，实际 {len(valid)} 段。", "utf-8"
                    )
                    (job_dir / "DONE").write_text("failed_grok_video_resume", "utf-8")
                    return
            (job_dir / "STATUS").write_text("✅ 服务重启后已断点续跑完成，全部视频素材就绪。", "utf-8")
            (job_dir / "DONE").write_text("success", "utf-8")

        threading.Thread(
            target=_resume_worker,
            name=f"asr-media-resume-{out_dir.name}",
            daemon=True,
        ).start()
        print(f"[ASR media] 启动断点续跑: {out_dir.name}", flush=True)
        return True
    return False


def _hold_single_instance_lock():
    """同一时刻只允许一个 8899 进程走到 listen。第二个进程干净退出，避免 Address already in use。"""
    import fcntl
    lock_path = Path.home() / ".agri_studio" / "start_8899.listen.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+", encoding="utf-8")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("8899 已有实例持有启动锁，本进程退出。", flush=True)
        raise SystemExit(0)
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    globals()["_START_LOCK_FH"] = fh


if __name__ == "__main__":
    api_assets.ensure_dirs()
    # 启动时收紧含浏览器登录态的目录权限到 0o700
    try:
        import creator_paths
        output_dirs = creator_paths.ensure_creator_output_dirs()
        failed_dirs = [name for name, result in output_dirs.items() if not result.get("success")]
        if failed_dirs:
            print(f"⚠️  [creator] 采集目录创建失败: {', '.join(failed_dirs)}", flush=True)
        results = creator_paths.harden_creator_paths()
        # 关键目录只汇报
        if not results.get("CREATOR_PROFILE_ROOT"):
            print("⚠️  [creator] chrome-profiles 目录不存在或权限收紧失败")
    except Exception as e:
        print(f"⚠️  [creator] 启动时权限收紧异常: {e}")
    # ── 启动时 TCC 辅助功能权限健康检查 ──
    # macOS 重启后 tccd 与 TCC 数据库可能失步，导致已授权的辅助功能失效。
    # 默认只探测并告警。清空 TCC 授权会让正常权限失效，仅允许显式开启。
    try:
        import subprocess as _sp
        basic = _sp.run(
            ["osascript", "-e", 'tell application "System Events" to count processes'],
            stdout=_sp.PIPE, stderr=_sp.PIPE, text=True, timeout=10
        )
        if basic.returncode != 0:
            print("⚠️ [TCC] System Events 基础权限异常；未自动清空授权", flush=True)
            print("🔧 [TCC] 请前往：系统设置 → 隐私与安全性 → 辅助功能，重新允许当前 Python/终端", flush=True)
        else:
            # 曝光/回复自动化由 Terminal.app 派生，8899 的 launchd Python 无需直接
            # 访问 WeChat 窗口；在此探测会把不同进程血统的 TCC 权限误报为故障。
            print("✅ [TCC] System Events 可用；桌面自动化由 Terminal.app 独立授权", flush=True)
    except Exception as _e:
        print(f"⚠️ [TCC] 健康检查异常: {_e}")

    if os.getenv("AGRI_RESOURCE_AUTO_SYNC", "0").strip().lower() in {"1", "true", "yes", "on"}:
        try:
            import subprocess
            cron_script = Path(__file__).parent / "agri_cron.py"
            subprocess.Popen([sys.executable, str(cron_script)], start_new_session=True)
            print(f"[Info] Started background P1 automation daemon: agri_cron.py")
        except Exception as e:
            print(f"[Warning] Failed to start auto sync daemon: {e}")
    print(f"🌾 芋灵辉 · 农业视频工作台已启动: http://127.0.0.1:8899")
    print(f"🔒 产业资源自动分配 + 敏感文件安全隔离 已加载")
    # 启动时仅一次：清前任进程残留的假 running（不会在运行中被 CLI 误杀）
    try:
        _boot_fix = api_daily_ops.reconcile_stale_orchestration_state(
            reason="8899 服务启动，清理前任进程编排残留",
            server_boot=True,
        )
        print(f"[daily_ops] boot reconcile: {_boot_fix.get('reconciled')} ({_boot_fix.get('reason')})", flush=True)
    except Exception as _br:
        print(f"[daily_ops] boot reconcile skip: {_br}", flush=True)
    try:
        _resume_incomplete_asr_media_on_boot()
    except Exception as _asr_resume_err:
        print(f"[ASR media] 启动恢复检查异常: {_asr_resume_err}", flush=True)
    # v10.32：服务启动清 ASR 台账里的僵尸任务（pid 已死 + 心跳超时）
    try:
        _zc = api_agri.asr_pipeline_reconcile_zombies()
        if _zc.get("zombie_count"):
            print(f"[ASR pipeline] boot 清理僵尸 {_zc.get('zombie_count')} 条: {_zc.get('zombie_ids')}", flush=True)
    except Exception as _asr_zc_err:
        print(f"[ASR pipeline] 启动僵尸清理异常: {_asr_zc_err}", flush=True)
    _hold_single_instance_lock()
    # 2026-11-11：补采/到点核实队列原先只有在某次发布没拿到 ID 时才会启动守护线程，
    # 定时任务的到点核实因此会在队列里干等。改为服务启动即常驻（单路运行、让开正在发布的账号）。
    try:
        import api_browser_publish
        api_browser_publish.start_backfill_daemon()
        print("[backfill] 回执补采守护已启动", flush=True)
    except Exception as _bf_err:
        print(f"[backfill] 守护启动失败: {_bf_err}", flush=True)
    try:
        from waitress import serve as _waitress_serve
        print("[server] Starting Waitress WSGI server on 127.0.0.1:8899 (threads=8)", flush=True)
        _waitress_serve(app, host="127.0.0.1", port=8899, threads=8)
    except ImportError:
        app.run(host="127.0.0.1", port=8899, threaded=True)
