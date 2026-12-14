"""
内容事业部 · 数据分析 Agent
内容表现分析、粉丝画像、作品表现、对标分析
"""
import json, time
from datetime import datetime
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "content"
DATA_DIR.mkdir(parents=True, exist_ok=True)
ANALYTICS_FILE = DATA_DIR / "analytics.json"


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _read_json(path, default=None):
    if not Path(path).exists():
        return default if default is not None else {}
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default if default is not None else {}


def _write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2))


# ── 账号数据看板 ──
def get_account_dashboard(account_id=None):
    """获取账号数据看板"""
    data = _read_json(ANALYTICS_FILE, {"accounts": {}, "overall": {}})

    if account_id and account_id in data["accounts"]:
        return {"success": True, "dashboard": data["accounts"][account_id]}

    # 汇总
    accounts = data["accounts"]
    total = {
        "followers": sum(a.get("followers", 0) for a in accounts.values()),
        "total_views": sum(a.get("total_views", 0) for a in accounts.values()),
        "total_likes": sum(a.get("total_likes", 0) for a in accounts.values()),
        "total_videos": sum(a.get("total_videos", 0) for a in accounts.values()),
        "avg_engagement": round(
            sum(a.get("engagement_rate", 0) for a in accounts.values()) / max(len(accounts), 1), 2
        ),
    }

    return {
        "success": True,
        "accounts": accounts,
        "overall": total,
        "timestamp": _now(),
    }


def update_account_metrics(account_id, metrics):
    """更新账号指标"""
    data = _read_json(ANALYTICS_FILE, {"accounts": {}, "overall": {}})
    if account_id not in data["accounts"]:
        data["accounts"][account_id] = {
            "account_id": account_id,
            "followers": 0,
            "total_views": 0,
            "total_likes": 0,
            "total_comments": 0,
            "total_shares": 0,
            "total_videos": 0,
            "engagement_rate": 0.0,
            "fans_growth_today": 0,
            "top_videos": [],
        }
    data["accounts"][account_id].update(metrics)
    data["accounts"][account_id]["updated_at"] = _now()

    # 计算互动率
    acc = data["accounts"][account_id]
    if acc["total_views"] > 0:
        acc["engagement_rate"] = round(
            (acc["total_likes"] + acc["total_comments"] + acc["total_shares"])
            / acc["total_views"] * 100, 2
        )

    _write_json(ANALYTICS_FILE, data)
    return {"success": True, "account": data["accounts"][account_id]}


# ── 内容表现分析 ──
def get_content_performance(limit=20):
    """获取内容表现排行"""
    data = _read_json(ANALYTICS_FILE, {"accounts": {}, "videos": []})
    videos = data.get("videos", [])
    videos.sort(key=lambda x: x.get("views", 0), reverse=True)
    return {"success": True, "videos": videos[:limit], "total": len(videos)}


def add_video_metrics(video_id, platform, metrics):
    """添加视频指标"""
    data = _read_json(ANALYTICS_FILE, {"accounts": {}, "videos": []})
    video = {
        "video_id": video_id,
        "platform": platform,
        **metrics,
        "recorded_at": _now(),
    }
    data.setdefault("videos", []).append(video)
    _write_json(ANALYTICS_FILE, data)
    return {"success": True, "video": video}


# ── 粉丝画像 ──
def get_fans_profile(account_id=None):
    """获取粉丝画像"""
    data = _read_json(ANALYTICS_FILE, {"accounts": {}, "fans_profile": {}})
    profile = data.get("fans_profile", {})
    if not profile:
        profile = {
            "gender": {"male": 65, "female": 35},
            "age": {"18-24": 10, "25-34": 30, "35-44": 35, "45+": 25},
            "region_top": [
                {"name": "山东", "pct": 15},
                {"name": "河南", "pct": 12},
                {"name": "河北", "pct": 10},
                {"name": "江苏", "pct": 8},
                {"name": "四川", "pct": 7},
            ],
            "interests": ["农业", "种植", "农村生活", "土地流转", "农业政策"],
        }
    return {"success": True, "profile": profile}


# ── 对标分析 ──
def get_benchmark_analysis():
    """获取对标账号分析"""
    return {
        "success": True,
        "benchmarks": [
            {"name": "三农领域TOP1", "followers": "500万+", "avg_views": "50万+", "content_type": "农村生活"},
            {"name": "农业技术TOP1", "followers": "300万+", "avg_views": "30万+", "content_type": "种植技术"},
            {"name": "土地流转TOP1", "followers": "100万+", "avg_views": "20万+", "content_type": "资源信息"},
        ],
        "our_position": {
            "followers": "待增长",
            "avg_views": "待提升",
            "advantage": "真实农业资源+AI驱动",
            "gap": "粉丝基数、内容频次",
        },
    }


# ── 每日内容统计 ──
def get_daily_content_stats():
    """每日内容生产统计"""
    from .planner import _read_jsonl as _r, TOPICS_FILE as TF, SCRIPTS_FILE as SF
    from .producer import _read_jsonl as _r2, TASKS_FILE as VTF
    from .publisher import _read_jsonl as _r3, PUBLISH_TASKS_FILE as PTF

    today = _now()[:10]

    topics = [t for t in _r(TF) if today in t.get("created_at", "")]
    scripts = [s for s in _r(SF) if today in s.get("created_at", "")]
    video_tasks = [v for v in _r2(VTF) if today in v.get("created_at", "")]
    publish_tasks = [p for p in _r3(PTF) if today in p.get("created_at", "")]

    return {
        "success": True,
        "date": today,
        "topics_created": len(topics),
        "scripts_generated": len(scripts),
        "videos_produced": len(video_tasks),
        "videos_published": len([p for p in publish_tasks if p.get("status") == "published"]),
        "videos_pending": len([p for p in publish_tasks if p.get("status") == "pending"]),
    }
