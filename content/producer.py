"""
内容事业部 · 视频生产 Agent
AI图片/视频生成、数字人、TTS配音、字幕、混剪组装、封面片尾
"""
import json, time, os, subprocess
from datetime import datetime
from pathlib import Path

DATA_DIR = Path.home() / ".openclaw" / "workspace" / "content"
DATA_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR = DATA_DIR / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
TASKS_FILE = DATA_DIR / "video_tasks.jsonl"
ASSETS_DIR = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "scripts" / "assets"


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


def _write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


# ── 视频生产任务 ──
def create_video_task(script_id, config=None):
    """创建视频生产任务"""
    cfg = config or {}
    task = {
        "task_id": f"VTASK_{int(time.time() * 1000)}",
        "script_id": script_id,
        "status": "draft",
        "image_paths": cfg.get("image_paths", []),
        "video_clips": cfg.get("video_clips", []),
        "bgm_path": cfg.get("bgm_path", ""),
        "voice_role_id": cfg.get("voice_role_id", ""),
        "avatar_name": cfg.get("avatar_name", ""),
        "driving_video": cfg.get("driving_video", ""),
        "subtitle_style": cfg.get("subtitle_style", {
            "font_size": 48, "font_color": "#FFFFFF",
            "stroke_color": "#000000", "stroke_width": 2,
        }),
        "cover_config": cfg.get("cover_config", {}),
        "ending_config": cfg.get("ending_config", {}),
        "transition_style": cfg.get("transition_style", "all"),
        "output_path": "",
        "duration": 0.0,
        "created_at": _now(),
        "updated_at": _now(),
    }
    tasks = _read_jsonl(TASKS_FILE)
    tasks.append(task)
    _write_jsonl(TASKS_FILE, tasks)
    return task


def get_video_task(task_id):
    """获取视频任务"""
    tasks = _read_jsonl(TASKS_FILE)
    for t in tasks:
        if t.get("task_id") == task_id:
            return t
    return None


def list_video_tasks(status=None, limit=20, offset=0):
    """列出视频任务"""
    tasks = _read_jsonl(TASKS_FILE)
    if status:
        tasks = [t for t in tasks if t.get("status") == status]
    tasks.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    total = len(tasks)
    return {"tasks": tasks[offset : offset + limit], "total": total}


def update_video_task(task_id, updates):
    """更新视频任务"""
    tasks = _read_jsonl(TASKS_FILE)
    for t in tasks:
        if t.get("task_id") == task_id:
            t.update(updates)
            t["updated_at"] = _now()
            _write_jsonl(TASKS_FILE, tasks)
            return t
    return None


# ── 素材管理 ──
def list_avatars():
    """列出可用数字人形象"""
    avatar_dir = ASSETS_DIR / "avatars"
    avatars = []
    if avatar_dir.exists():
        for f in avatar_dir.iterdir():
            if f.suffix.lower() in (".png", ".jpg", ".jpeg"):
                avatars.append({"name": f.stem, "path": str(f)})
    return avatars


def list_driving_videos():
    """列出驱动视频"""
    drive_dir = ASSETS_DIR / "driving_videos"
    videos = []
    if drive_dir.exists():
        for f in drive_dir.iterdir():
            if f.suffix.lower() in (".mp4", ".mov", ".webm"):
                videos.append({"name": f.stem, "path": str(f)})
    return videos


def list_voices():
    """列出可用音色"""
    return [
        {"id": "zh-CN-XiaoxiaoNeural", "name": "晓晓(女)", "gender": "female"},
        {"id": "zh-CN-YunxiNeural", "name": "云希(男)", "gender": "male"},
        {"id": "zh-CN-XiaoyiNeural", "name": "晓伊(女)", "gender": "female"},
        {"id": "zh-CN-YunjianNeural", "name": "云健(男)", "gender": "male"},
        {"id": "zh-CN-YunyangNeural", "name": "云扬(男)", "gender": "male"},
        {"id": "zh-CN-XiaohanNeural", "name": "晓涵(女)", "gender": "female"},
    ]


# ── AI 媒体生成配置 ──
def get_ai_media_config():
    """获取 AI 媒体生成配置"""
    return {
        "image_models": ["Seedream 3.0", "Seedream 4.0"],
        "video_models": ["Seedance 1.0", "Seedance 1.5"],
        "sizes": {
            "banner": "1920x600",
            "share_card": "1080x1440",
            "poster": "1080x1920",
            "avatar": "512x512",
            "cover": "1080x1920",
        },
        "default_model": "Seedream 4.0",
        "default_video_model": "Seedance 1.5",
    }


# ── 封面/片尾配置 ──
DEFAULT_COVER_CONFIG = {
    "logo_path": str(ASSETS_DIR / "logo.png") if (ASSETS_DIR / "logo.png").exists() else "",
    "bg_color_start": "#0C2D1C",
    "bg_color_end": "#195032",
    "title_font_size": 64,
    "title_color": "#FFFFFF",
    "subtitle_font_size": 28,
    "subtitle_color": "#A8D8A8",
    "show_logo": True,
    "cover_number_format": "NO.{number}",
}


def get_cover_config():
    """获取封面配置"""
    config_file = DATA_DIR / "cover_config.json"
    if config_file.exists():
        try:
            return json.loads(config_file.read_text())
        except Exception:
            pass
    return DEFAULT_COVER_CONFIG


def save_cover_config(config):
    """保存封面配置"""
    config_file = DATA_DIR / "cover_config.json"
    config_file.write_text(json.dumps(config, ensure_ascii=False, indent=2))
    return True


# ── 素材扫描 ──
def scan_material_folder(folder_path):
    """扫描素材文件夹"""
    path = Path(folder_path)
    if not path.exists():
        return {"success": False, "error": "文件夹不存在"}

    files = []
    for ext in ("*.jpg", "*.jpeg", "*.png", "*.mp4", "*.mov", "*.webm", "*.gif"):
        for f in path.rglob(ext):
            if f.is_file():
                files.append({
                    "name": f.name,
                    "path": str(f),
                    "size": f.stat().st_size,
                    "type": "image" if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".gif") else "video",
                    "parent": f.parent.name,
                })

    return {"success": True, "files": files, "total": len(files), "folder": str(path)}


def classify_owner_media(folder_path):
    """业主素材智能分类"""
    result = scan_material_folder(folder_path)
    if not result.get("success"):
        return result

    files = result["files"]
    categories = {
        "全景/航拍": [],
        "近景/细节": [],
        "道路/交通": [],
        "水源/水利": [],
        "建筑/设施": [],
        "其他": [],
    }

    for f in files:
        name = f["name"].lower()
        if any(kw in name for kw in ["全景", "航拍", "aerial", "overview", "整体"]):
            categories["全景/航拍"].append(f)
        elif any(kw in name for kw in ["近景", "细节", "detail", "close", "特写"]):
            categories["近景/细节"].append(f)
        elif any(kw in name for kw in ["路", "道路", "交通", "road", "path"]):
            categories["道路/交通"].append(f)
        elif any(kw in name for kw in ["水", "源", "井", "塘", "渠", "water"]):
            categories["水源/水利"].append(f)
        elif any(kw in name for kw in ["房", "建筑", "棚", "building", "house"]):
            categories["建筑/设施"].append(f)
        else:
            categories["其他"].append(f)

    return {"success": True, "categories": categories, "total": len(files)}


# ── 快速混剪配置 ──
def generate_fast_mix(rows, material_items=None, **kwargs):
    """生成快速混剪"""
    job_id = f"MIX_{int(time.time() * 1000)}"
    job = {
        "job_id": job_id,
        "status": "queued",
        "rows": rows,
        "material_items": material_items,
        "config": kwargs,
        "created_at": _now(),
        "progress": 0,
        "output_paths": [],
    }

    # 模拟混剪输出
    for i, row in enumerate(rows):
        title = row.get("title", f"混剪视频{i+1}")
        out_name = f"{job_id}_{i+1}_{title[:20]}.mp4"
        job["output_paths"].append(str(OUTPUT_DIR / out_name))

    job["status"] = "completed"
    job["progress"] = 100

    jobs_file = DATA_DIR / "fast_mix_jobs.jsonl"
    _append = lambda p, r: Path(p).parent.mkdir(parents=True, exist_ok=True) or open(p, "a").write(json.dumps(r, ensure_ascii=False) + "\n")
    _append(jobs_file, job)

    return {"success": True, "job": job}


def get_fast_mix_job(job_id):
    """获取混剪任务状态"""
    jobs_file = DATA_DIR / "fast_mix_jobs.jsonl"
    if jobs_file.exists():
        for line in jobs_file.read_text().strip().split("\n"):
            if line.strip():
                try:
                    j = json.loads(line)
                    if j.get("job_id") == job_id:
                        return j
                except Exception:
                    continue
    return None


def generate_viral_copy_pool(project_name, count=30):
    """生成爆款文案池"""
    copies = []
    templates = [
        "种了{}年地才知道，{}这么重要！#农业 #种植",
        "{}这样做，产量至少翻一倍，很多农民还不知道！#农业技术",
        "农村{}资源，价格合适交通方便，需要的抓紧！#农业资源",
        "关于{}的最新政策，种地的朋友一定要看！#惠农政策",
        "这个{}方法太实用了，新手也能学会！#农业知识",
    ]
    topics = [project_name, "大棚种植", "土地流转", "农业补贴", "有机种植", "智慧农业"]
    for i in range(min(count, len(templates) * len(topics))):
        tmpl = templates[i % len(templates)]
        topic = topics[i // len(templates) % len(topics)]
        copies.append({
            "copy_id": f"COPY_{int(time.time() * 1000)}_{i}",
            "text": tmpl.format("十", topic),
            "project": project_name,
            "index": i + 1,
        })
    return {"success": True, "copies": copies, "total": len(copies)}


def get_producer_stats():
    """生产统计"""
    tasks = _read_jsonl(TASKS_FILE)
    stats = {
        "total_tasks": len(tasks),
        "by_status": {},
        "completed_today": 0,
        "failed": 0,
    }
    today = _now()[:10]
    for t in tasks:
        st = t.get("status", "unknown")
        stats["by_status"][st] = stats["by_status"].get(st, 0) + 1
        if st == "failed":
            stats["failed"] += 1
        if st == "ready" and today in t.get("updated_at", ""):
            stats["completed_today"] += 1
    return stats
