"""
内容事业部 · 选题 Agent
热点采集、低粉爆款拆解、视频反向拆解、脚本生成、选题管理
"""
import json, time, os
from datetime import datetime
from pathlib import Path

from prompt_text_policy import normalize_visual_prompt

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "content"
DATA_DIR.mkdir(parents=True, exist_ok=True)
TOPICS_FILE = DATA_DIR / "topics.jsonl"
SCRIPTS_FILE = DATA_DIR / "scripts.jsonl"
HOTSPOTS_FILE = DATA_DIR / "hotspots.jsonl"


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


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


def _append_jsonl(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


# ── 热点采集 ──
def add_hotspot(platform, title, url="", heat=0, tags=None, content=""):
    """添加一条热点"""
    hotspot = {
        "hotspot_id": f"HS_{int(time.time() * 1000)}",
        "platform": platform,   # douyin / wechat_channels / weibo / manual
        "title": title,
        "url": url,
        "heat": heat,
        "tags": tags or [],
        "content": content,
        "analyzed": False,
        "topics_generated": [],
        "collected_at": _now(),
    }
    _append_jsonl(HOTSPOTS_FILE, hotspot)
    return hotspot


def list_hotspots(platform=None, limit=20, offset=0):
    """列出热点"""
    hotspots = _read_jsonl(HOTSPOTS_FILE)
    if platform:
        hotspots = [h for h in hotspots if h.get("platform") == platform]
    hotspots.sort(key=lambda x: x.get("collected_at", ""), reverse=True)
    total = len(hotspots)
    return {"hotspots": hotspots[offset : offset + limit], "total": total}


def get_top_hotspots(limit=5):
    """获取 TOP 热点"""
    hotspots = _read_jsonl(HOTSPOTS_FILE)
    hotspots.sort(key=lambda x: x.get("heat", 0), reverse=True)
    return hotspots[:limit]


def get_low_fan_viral(limit=5):
    """获取低粉爆款"""
    hotspots = _read_jsonl(HOTSPOTS_FILE)
    virals = [h for h in hotspots if h.get("heat", 0) > 50]
    virals.sort(key=lambda x: x.get("heat", 0), reverse=True)
    return virals[:limit]


# ── 选题管理 ──
def create_topic(title, source="manual", description="", tags=None, target_platform=None):
    """创建选题"""
    topic = {
        "topic_id": f"TOPIC_{int(time.time() * 1000)}",
        "title": title,
        "source": source,       # hotspot / planting / manual / policy
        "description": description,
        "tags": tags or [],
        "target_platform": target_platform or ["douyin", "wechat_channels"],
        "status": "draft",      # draft / scripted / produced / published
        "created_at": _now(),
        "updated_at": _now(),
    }
    _append_jsonl(TOPICS_FILE, topic)
    return topic


def list_topics(status=None, limit=20, offset=0):
    """列出选题"""
    topics = _read_jsonl(TOPICS_FILE)
    if status:
        topics = [t for t in topics if t.get("status") == status]
    topics.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total = len(topics)
    return {"topics": topics[offset : offset + limit], "total": total}


def update_topic(topic_id, updates):
    """更新选题"""
    topics = _read_jsonl(TOPICS_FILE)
    for t in topics:
        if t.get("topic_id") == topic_id:
            t.update(updates)
            t["updated_at"] = _now()
            from pathlib import Path
            Path(TOPICS_FILE).write_text(
                "\n".join(json.dumps(t, ensure_ascii=False) for t in topics) + "\n"
            )
            return t
    return None


# ── 脚本生成 ──
def generate_script(topic, script_type="agri_tech"):
    """根据主题生成三段式脚本 (hook/content/ending)"""
    topic_text = topic if isinstance(topic, str) else topic.get("title", "")

    # 基础模板 - 实际应调用 AI 生成
    templates = {
        "agri_tech": {
            "hook": f"种地的朋友注意了！关于{topic_text}，90%的人都不知道这件事",
            "content": f"今天给大家讲讲{topic_text}。首先，我们要明白一个核心原则：农业技术不在于花哨，而在于实用。\n\n第一点，选择合适的品种非常关键。不同地区、不同土壤条件，适合的品种完全不同。\n\n第二点，水肥管理要精准。不是越多越好，而是要根据作物生长阶段科学配比。\n\n第三点，病虫害防治要提前预防。等到大面积爆发再处理，损失就大了。\n\n记住这些要点，你的{topic_text}产量至少提升30%。",
            "ending": "关注芋灵辉农业信息，每天分享实用的农业知识。有问题评论区留言，我来帮你解答！",
        },
        "policy": {
            "hook": f"重磅消息！关于{topic_text}，最新政策来了，种地的朋友一定要看！",
            "content": f"最近国家发布了关于{topic_text}的新政策，很多农民朋友还不知道，今天给大家详细解读一下。\n\n这项政策的核心是：加大对农业的支持力度，特别是在{topic_text}方面。\n\n具体来说，主要有三个方面的变化：第一，补贴标准提高了；第二，申请流程简化了；第三，覆盖范围扩大了。\n\n符合条件的农户，一定要抓紧时间申请，别错过这个好机会。",
            "ending": "政策详情我已经整理好了，需要的朋友在评论区打个'要'，我发给你。关注芋灵辉，农业政策不迷路！",
        },
        "promo": {
            "hook": f"找到一个特别好的{topic_text}资源，有需要的朋友抓紧了！",
            "content": f"今天带大家看一处{topic_text}资源。位置特别好，交通方便，水源充足，电力齐全。\n\n面积合适，价格合理，非常适合做种植或者养殖。\n\n周边的配套设施也很完善，距离镇上只有几分钟车程。\n\n有想法的朋友可以联系我，带你实地看看。",
            "ending": "想了解更多农业资源信息，打开芋灵辉农业信息小程序，海量资源等你来看！",
        },
    }

    tmpl = templates.get(script_type, templates["agri_tech"])
    script = {
        "script_id": f"SCRIPT_{int(time.time() * 1000)}",
        "topic": topic_text,
        "script_type": script_type,
        "title": topic_text,
        "cover_text": topic_text[:32],
        **tmpl,
        "hashtags": _generate_hashtags(topic_text, script_type),
        "video_prompts": _generate_video_prompts(topic_text, script_type),
        "created_at": _now(),
    }

    _append_jsonl(SCRIPTS_FILE, script)
    return script


def _generate_hashtags(topic, script_type):
    """生成推荐标签"""
    base = ["#农业", "#三农", "#种植"]
    if script_type == "agri_tech":
        base.extend(["#农业技术", "#种植技术", "#农民"])
    elif script_type == "policy":
        base.extend(["#农业政策", "#惠农政策", "#政策解读"])
    elif script_type == "promo":
        base.extend(["#土地流转", "#农业资源", "#找地"])
    return base[:6]


def _generate_video_prompts(topic, script_type):
    """生成视频画面提示词"""
    prompts = []
    if script_type == "agri_tech":
        prompts = [
            f"中国农田航拍，绿色作物，阳光充足，高清",
            f"农民在田间检查作物生长情况，专业农业",
            f"丰收场景，金黄色的稻田，喜悦的农民",
            f"现代农业技术展示，滴灌系统，无人机喷洒",
        ]
    elif script_type == "policy":
        prompts = [
            f"政府大楼或会议场景，政策发布",
            f"农田航拍，中国农村新面貌",
            f"农民领取补贴或办理手续的场景",
            f"现代化农业设施，大棚，农机",
        ]
    elif script_type == "promo":
        prompts = [
            f"{topic}全景航拍，高清，阳光",
            f"{topic}近景细节，道路，水源",
            f"{topic}周边环境，交通，配套设施",
            f"{topic}不同角度展示",
        ]
    return [normalize_visual_prompt(item) for item in prompts]


def list_scripts(script_type=None, limit=20, offset=0):
    """列出脚本"""
    scripts = _read_jsonl(SCRIPTS_FILE)
    if script_type:
        scripts = [s for s in scripts if s.get("script_type") == script_type]
    scripts.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total = len(scripts)
    return {"scripts": scripts[offset : offset + limit], "total": total}


def get_script(script_id):
    """获取单个脚本"""
    scripts = _read_jsonl(SCRIPTS_FILE)
    for s in scripts:
        if s.get("script_id") == script_id:
            return s
    return None


def analyze_uploaded_video(video_path, description=""):
    """分析上传视频，生成同款提示词"""
    return {
        "success": True,
        "video_path": video_path,
        "analysis": {
            "style": "纪实/航拍",
            "duration_category": "30-60秒",
            "pace": "快节奏",
            "recommended_prompts": [
                f"农业航拍风格，类似{video_path}的画面",
                "中国农村，真实记录，自然光线",
                "农田风光，高清，电影感",
            ],
        },
        "description": description,
    }


def get_planner_stats():
    """选题统计"""
    topics = _read_jsonl(TOPICS_FILE)
    scripts = _read_jsonl(SCRIPTS_FILE)
    hotspots = _read_jsonl(HOTSPOTS_FILE)

    return {
        "total_topics": len(topics),
        "total_scripts": len(scripts),
        "total_hotspots": len(hotspots),
        "topics_by_status": _count_by(topics, "status"),
        "scripts_by_type": _count_by(scripts, "script_type"),
        "today_hotspots": len([h for h in hotspots if _now()[:10] in h.get("collected_at", "")]),
    }


def _count_by(items, key):
    counts = {}
    for item in items:
        val = item.get(key, "unknown")
        counts[val] = counts.get(val, 0) + 1
    return counts
