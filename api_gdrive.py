#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
api_gdrive.py - 8899 工作台 Google Drive 云盘素材挂载与拉取引擎
==============================================================
核心定位：
1. 本地直联：无缝对接 macOS 官方 CloudStorage 挂载点（your-email@example.com，5TB空间）。
2. 云盘素材浏览：毫秒级树状扫描图片、视频与音视频资产，提供 live 缩略图与在线预览。
3. 一键合片导入：将云盘素材批量拉取或设为当前混剪/视频创作素材目录，无需人工反复拷贝。
4. 严格安全审计：坚决防御目录穿越，保护系统级安全与业务隔离红线。
"""

import os
import re
import shutil
import time
import uuid
from pathlib import Path
from datetime import datetime

# 基础目录配置
HOME = Path.home()
GDRIVE_BASE = HOME / "Library" / "CloudStorage" / "GoogleDrive-your-email@example.com" / "我的云端硬盘"
GDRIVE_FALLBACK_BASE = HOME / "Library" / "CloudStorage"
IMPORTED_MATERIALS_ROOT = HOME / "LivePortrait" / "agri_photo_lib" / "GoogleDrive_已拉取素材"

MEDIA_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac"}


def _resolve_gdrive_root() -> Path | None:
    """自动探查并获取首选的 Google Drive 挂载路径"""
    if GDRIVE_BASE.exists() and GDRIVE_BASE.is_dir():
        return GDRIVE_BASE

    # 动态探查 fallback
    if GDRIVE_FALLBACK_BASE.exists():
        for d in sorted(GDRIVE_FALLBACK_BASE.iterdir()):
            if d.is_dir() and d.name.startswith("GoogleDrive-"):
                drive_sub = d / "我的云端硬盘"
                if drive_sub.exists() and drive_sub.is_dir():
                    return drive_sub
                return d
    return None


def get_gdrive_status() -> dict:
    """获取 Google Drive 本地挂载与云端配置状态"""
    root = _resolve_gdrive_root()
    is_mounted = root is not None and root.exists()

    # 快捷素材文件夹推荐清单
    quick_folders = []
    if is_mounted:
        candidates = [
            ("本机归档/03_图片", "🖼️ 图片归档素材", "image"),
            ("本机归档/04_视频成片", "🎬 历史视频成片", "video"),
            ("本机归档/06_矩阵成片", "📱 矩阵分发成片", "video"),
            ("本机归档/07_短剧交付", "🎭 短剧交付素材", "video"),
            ("8899_Agri_KnowledgeBase/02_账号管理与视频分发（Agri Matrix）", "📁 矩阵分发资产库", "mixed"),
        ]
        for rel, title, kind in candidates:
            p = root / rel
            if p.exists() and p.is_dir():
                quick_folders.append({
                    "rel_path": rel,
                    "title": title,
                    "kind": kind,
                    "abs_path": str(p),
                })

    return {
        "success": True,
        "mounted": is_mounted,
        "account": "your-email@example.com",
        "quota_total": "5 TB",
        "quota_used": "约 932 MB",
        "root_path": str(root) if root else "",
        "quick_folders": quick_folders,
    }


def _safe_resolve_gdrive_path(rel_path: str = "") -> Path | None:
    """严格防御路径穿越，确保解析路径落在 Google Drive 根目录内"""
    root = _resolve_gdrive_root()
    if not root:
        return None
    clean = (rel_path or "").strip().lstrip("/")
    target = (root / clean).resolve(strict=False)
    try:
        target.relative_to(root)
        return target
    except ValueError:
        return None


def list_gdrive_folder(rel_path: str = "", filter_type: str = "all") -> dict:
    """
    列出 Google Drive 指定目录下的子文件夹及媒体文件，自动注册媒体预览 URL
    filter_type: all | media | image | video | audio
    """
    root = _resolve_gdrive_root()
    if not root or not root.exists():
        return {"success": False, "error": "Google Drive 未挂载，请先启动 Google Drive 客户端"}

    target = _safe_resolve_gdrive_path(rel_path)
    if not target or not target.exists():
        return {"success": False, "error": f"目录不存在或访问越权: {rel_path}"}
    if not target.is_dir():
        return {"success": False, "error": f"指定路径不是目录: {rel_path}"}

    try:
        from api_matrix_publish import register_media_path
    except ImportError:
        register_media_path = None

    folders = []
    files = []

    try:
        for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            name = item.name
            if name.startswith(".") or name.startswith("~"):
                continue

            rel_str = str(item.relative_to(root))

            if item.is_dir():
                folders.append({
                    "name": name,
                    "rel_path": rel_str,
                    "abs_path": str(item),
                    "is_dir": True,
                    "type": "folder",
                })
            elif item.is_file():
                ext = item.suffix.lower()
                is_video = ext in VIDEO_EXTS
                is_image = ext in IMAGE_EXTS
                is_audio = ext in AUDIO_EXTS

                if filter_type == "image" and not is_image:
                    continue
                if filter_type == "video" and not is_video:
                    continue
                if filter_type == "media" and not (is_image or is_video):
                    continue
                if filter_type == "audio" and not is_audio:
                    continue

                stat = item.stat()
                size = stat.st_size
                size_human = f"{size / 1024:.1f} KB" if size < 1024 * 1024 else f"{size / (1024 * 1024):.1f} MB"
                mtime_str = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")

                # 媒体预览 URL 自动注册
                media_url = ""
                if (is_image or is_video) and register_media_path:
                    try:
                        res = register_media_path(str(item), kind="video" if is_video else "image")
                        if res.get("success"):
                            media_url = res.get("media_url", "")
                    except Exception:
                        pass

                files.append({
                    "name": name,
                    "rel_path": rel_str,
                    "abs_path": str(item),
                    "is_dir": False,
                    "type": "video" if is_video else "image" if is_image else "audio" if is_audio else "other",
                    "ext": ext,
                    "size": size,
                    "size_human": size_human,
                    "mtime": mtime_str,
                    "media_url": media_url,
                })

        return {
            "success": True,
            "current_rel_path": rel_path.strip().lstrip("/"),
            "current_abs_path": str(target),
            "folder_count": len(folders),
            "file_count": len(files),
            "folders": folders,
            "files": files,
        }
    except Exception as e:
        return {"success": False, "error": f"读取目录失败: {e}"}


def import_gdrive_materials(source_paths: list, target_subfolder: str = "") -> dict:
    """
    将选中的 Google Drive 素材拉取导入到 8899 本地素材库目录中，
    避免云端单点故障，确保 Remotion / FFmpeg 渲染时 100% 本地极速读取。
    """
    if not source_paths or not isinstance(source_paths, list):
        return {"success": False, "error": "请提供要导入的素材路径列表"}

    root = _resolve_gdrive_root()
    if not root:
        return {"success": False, "error": "Google Drive 未挂载"}

    sub = (target_subfolder or "").strip().replace("/", "_").replace("\\", "_")
    if not sub:
        sub = datetime.now().strftime("%Y%m%d_%H%M%S")

    dest_dir = IMPORTED_MATERIALS_ROOT / sub
    dest_dir.mkdir(parents=True, exist_ok=True)

    imported_files = []
    failed_files = []

    for src_str in source_paths:
        src_path = Path(src_str).expanduser().resolve(strict=False)
        # 安全校验必须来自 Google Drive
        try:
            src_path.relative_to(root)
        except ValueError:
            failed_files.append({"path": src_str, "error": "文件不在 Google Drive 授权范围内"})
            continue

        if not src_path.exists() or not src_path.is_file():
            failed_files.append({"path": src_str, "error": "文件不存在"})
            continue

        dest_file = dest_dir / src_path.name
        # 防同名冲突
        if dest_file.exists():
            stem, ext = src_path.stem, src_path.suffix
            dest_file = dest_dir / f"{stem}_{int(time.time())}{ext}"

        try:
            shutil.copy2(src_path, dest_file)
            imported_files.append({
                "source": str(src_path),
                "local_path": str(dest_file),
                "name": dest_file.name,
                "size": dest_file.stat().st_size,
            })
        except Exception as e:
            failed_files.append({"path": src_str, "error": str(e)})

    return {
        "success": True,
        "imported_count": len(imported_files),
        "failed_count": len(failed_files),
        "dest_dir": str(dest_dir),
        "imported_files": imported_files,
        "failed_files": failed_files,
    }


# ==============================================================================
# 全盘智能寻材与端到端出片核心引擎
# ==============================================================================

AGRICULTURAL_DOMAIN_TERMS = [
    "大棚", "温室", "变压器", "用电", "电箱", "三相电", "水渠", "排水", "排涝",
    "水利", "灌溉", "道路", "路况", "大车", "运输", "水稻", "稻田", "梯田",
    "农机", "收割机", "拖拉机", "果园", "果树", "采摘", "蔬菜", "土壤", "地块",
    "实勘", "核验", "采购", "急单", "走货", "冷链", "装车", "脆李", "李子", "合同", "审批", "退租",
    "补贴", "算账", "成本", "播种", "无人机", "植保", "育苗", "大田", "玉米", "小麦",
    "柑橘", "葡萄", "苹果", "茶叶", "茶园", "池塘", "鱼塘", "养殖", "畜牧", "土地", "流转", "招商",
    "交割", "权属", "亩产", "丰收", "秋收", "春耕", "施肥", "除草", "化肥", "有机肥",
    "短剧", "成片", "视频", "矩阵", "拍摄", "交付", "素材", "航拍", "全景", "特写"
]

STOP_WORDS = {
    "这个", "那个", "一个", "我们", "你们", "他们", "自己", "可以", "没有", "因为", "所以", "如果",
    "但是", "而且", "还是", "以及", "通过", "进行", "关于", "对于", "由于", "虽然", "尽管", "大家",
    "今天", "明天", "现在", "就是", "不是", "怎么", "什么", "怎样", "为什么", "很多", "非常", "特别",
    "www", "com", "http", "https"
}


def _extract_keywords(text: str) -> list[str]:
    """从选题、文案中抽取农业实体与核心意图关键词"""
    if not text:
        return []
    text_clean = str(text).strip()
    keywords = set()

    # 1. 优先匹配农业与实拍领域核心实体词
    for term in AGRICULTURAL_DOMAIN_TERMS:
        if term in text_clean:
            keywords.add(term)

    # 2. 连续中文字符片段提取 (2-6字)
    chinese_segments = re.findall(r'[一-龥]{2,6}', text_clean)
    for seg in chinese_segments:
        if seg not in STOP_WORDS and len(seg) >= 2:
            keywords.add(seg)
            if len(seg) >= 4:
                keywords.add(seg[:2])
                keywords.add(seg[2:4])

    # 3. 英文与数字编号提取 (如 2026, YLH, 1080p 等)
    alphanumeric = re.findall(r'[a-zA-Z0-9_\-]{2,}', text_clean)
    for token in alphanumeric:
        token_low = token.lower()
        if token_low not in STOP_WORDS and len(token_low) >= 3:
            keywords.add(token_low)

    return sorted(list(keywords), key=lambda x: -len(x))


def auto_discover_gdrive_materials(
    topic: str = "",
    copywriting: str = "",
    count: int = 15,
    media_type: str = "all",
    min_score: float = 0.0,
) -> dict:
    """
    全盘智能寻材引擎：
    根据输入的选题/标题/口播文案，自主检索挂载的 Google Drive 云盘资产，
    计算语义匹配度、高画质资产权重、目录评级，自动筛选并按匹配度降序返回候选素材清单，
    并自动为前端挂载实时预览 URL。
    media_type: "all" | "video" | "image"
    """
    root = _resolve_gdrive_root()
    if not root or not root.exists():
        return {"success": False, "error": "Google Drive 未挂载，请先启动 Google Drive 客户端"}

    try:
        from api_matrix_publish import register_media_path, is_sensitive_media_path, load_disqualified_materials
        disqualified_map = load_disqualified_materials()
        disqualified_keys = set(disqualified_map.keys()) if isinstance(disqualified_map, dict) else set()
    except Exception:
        register_media_path = None
        is_sensitive_media_path = lambda p: False
        disqualified_keys = set()

    full_text = f"{topic or ''} {copywriting or ''}".strip()
    full_text_low = full_text.lower()
    is_foreign_trade_query = any(k in full_text_low for k in ("外贸", "uqd", "procooling", "lanke", "export", "出海", "海外", "样品拆箱"))

    keywords = _extract_keywords(full_text)

    scored_items = []
    total_scanned = 0

    target_video_only = media_type == "video"
    target_image_only = media_type == "image"

    now_ts = time.time()

    # 遍历 Google Drive 全盘媒体资产 (防御 macOS CloudStorage [Errno 11] 死锁与占位符异常)
    def _safe_iter_files(base_dir):
        try:
            with os.scandir(base_dir) as it:
                for entry in it:
                    try:
                        ename = entry.name
                        if ename.startswith(".") or ename.startswith("~"):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            yield from _safe_iter_files(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            yield Path(entry.path)
                    except (OSError, PermissionError):
                        continue
        except (OSError, PermissionError):
            return

    try:
        for p in _safe_iter_files(root):
            name = p.name
            ext = p.suffix.lower()
            if ext not in MEDIA_EXTS:
                continue

            total_scanned += 1
            is_video = ext in VIDEO_EXTS
            is_image = ext in IMAGE_EXTS

            if target_video_only and not is_video:
                continue
            if target_image_only and not is_image:
                continue

            # 安全与黑名单过滤 (内存高速O(1)比对，避免触发CloudStorage内容读取)
            p_str = str(p)
            if name in disqualified_keys or p_str in disqualified_keys:
                continue
            if is_sensitive_media_path(p_str):
                continue

            try:
                stat = p.stat()
            except Exception:
                continue

            sz = stat.st_size
            mtime = stat.st_mtime
            fname_low = name.lower()
            try:
                rel_p = p.relative_to(root)
                rel_str = str(rel_p)
                rel_str_low = rel_str.lower()
            except Exception:
                rel_str = name
                rel_str_low = fname_low

            # 严格业务隔离红线：UQD/外贸资料专属于外贸业务，非外贸查询严禁混入国内三农
            is_ft_material = any(k in rel_str_low for k in ("优冷", "uqd", "procooling", "lanke", "外贸", "lao w"))
            if not is_foreign_trade_query and is_ft_material:
                continue
            if is_foreign_trade_query and not is_ft_material:
                # 外贸查询优先外贸素材
                pass

            score = 0.0
            matched_keywords = []

            # 1. 关键词语义匹配 (命中实体给予最高权重)
            for kw in keywords:
                kw_low = kw.lower()
                if kw_low in fname_low:
                    score += 50.0
                    matched_keywords.append(f"文件名:{kw}")
                elif kw_low in rel_str_low:
                    score += 20.0
                    matched_keywords.append(f"路径:{kw}")

            # 2. 高价值目录权重
            if any(k in rel_str_low for k in ("04_视频成片", "06_矩阵成片", "07_短剧交付")):
                score += 30.0
            elif any(k in rel_str_low for k in ("03_图片", "02_账号管理与视频分发")):
                score += 20.0
            elif "01_得到课程" in rel_str_low:
                score += 2.0

            # 如果存在关键词查询且当前素材未命中任何关键词，降低其目录底分优先级
            if keywords and not matched_keywords:
                score = score * 0.3

            # 3. 媒体形态偏好 (短视频/合片优先采用动态视频)
            if is_video:
                score += 25.0
                if sz > 5 * 1024 * 1024:  # > 5MB 高清视频
                    score += 10.0
            elif is_image:
                if 200 * 1024 <= sz <= 20 * 1024 * 1024:  # 高清图片
                    score += 5.0

            # 4. 时效性加分 (最近30天内修改)
            age_days = (now_ts - mtime) / 86400.0
            if age_days < 30:
                score += 10.0
            elif age_days < 90:
                score += 5.0

            if score < min_score:
                continue

            size_human = f"{sz / 1024:.1f} KB" if sz < 1024 * 1024 else f"{sz / (1024 * 1024):.1f} MB"
            mtime_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")

            scored_items.append({
                "id": f"gmat_{abs(hash(str(p))) % 100000000:08d}",
                "name": name,
                "path": str(p),
                "rel_path": rel_str,
                "type": "video" if is_video else "image",
                "ext": ext,
                "size": sz,
                "size_human": size_human,
                "mtime": mtime_str,
                "score": round(score, 1),
                "matched_keywords": matched_keywords[:5],
                "selected": True,
            })

    except Exception as e:
        return {"success": False, "error": f"全盘扫描检索异常: {e}"}

    # 按综合得分降序排列
    scored_items.sort(key=lambda x: -x["score"])

    # 截取前 count 个候选并注册预览 URL
    top_items = scored_items[:count]
    if register_media_path:
        for it in top_items:
            try:
                res = register_media_path(it["path"], kind=it["type"])
                if res.get("success"):
                    it["media_url"] = res.get("url", "")
                    it["media_id"] = res.get("media_id", "")
            except Exception:
                pass

    return {
        "success": True,
        "query": {
            "topic": topic,
            "copywriting_len": len(copywriting or ""),
            "keywords": keywords,
            "media_type": media_type,
            "min_score": min_score,
        },
        "total_scanned": total_scanned,
        "matched_count": len(scored_items),
        "total_matched": len(scored_items),
        "count": len(top_items),
        "items": top_items,
        "materials": top_items,
    }


def apply_gdrive_materials_to_pool(items: list, clear_existing: bool = False, pool_category: str = "GoogleDrive全盘寻材") -> dict:
    """
    将自动寻得或指定的 Google Drive 素材注入 8899 FastMix 素材池 (materials.json)，
    支持去重合并或完全替换，打上标签并勾选选中，立即生效于混剪任务。
    """
    if not items or not isinstance(items, list):
        return {"success": False, "error": "请提供要注入素材池的列表"}

    try:
        from api_matrix_publish import MATERIALS_FILE, _read_json, _write_json, register_media_path
    except ImportError:
        import creator_paths
        MATERIALS_FILE = creator_paths.MATRIX_MATERIALS_FILE
        import json
        def _read_json(f, d):
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                return d
        def _write_json(f, data):
            f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        register_media_path = None

    state = _read_json(MATERIALS_FILE, {"folders": [], "items": []})
    existing_items = [] if clear_existing else (state.get("items") or [])
    existing_paths = {str(it.get("path") or "") for it in existing_items if it.get("path")}

    added_items = []
    folders_set = set(state.get("folders") or [])

    for raw_it in items:
        if isinstance(raw_it, dict):
            p_str = str(raw_it.get("path") or "").strip()
        else:
            p_str = str(raw_it or "").strip()

        if not p_str or p_str in existing_paths:
            continue

        p = Path(p_str).expanduser()
        if not p.exists() or not p.is_file():
            continue

        ext = p.suffix.lower()
        if ext not in MEDIA_EXTS:
            continue

        is_video = ext in VIDEO_EXTS
        media_id = ""
        media_url = ""
        if register_media_path:
            try:
                m_res = register_media_path(str(p), kind="video" if is_video else "image")
                if m_res.get("success"):
                    media_id = m_res.get("media_id", "")
                    media_url = m_res.get("url", "")
            except Exception:
                pass

        folders_set.add(str(p.parent))
        item_entry = {
            "id": f"gdrive_{abs(hash(str(p))) % 100000000:08d}",
            "media_id": media_id,
            "media_url": media_url,
            "folder": str(p.parent),
            "path": str(p),
            "name": p.name,
            "type": "video" if is_video else "image",
            "tag": pool_category,
            "selected": True,
            "readable": True,
            "source": "gdrive_auto_discover",
        }
        existing_items.append(item_entry)
        existing_paths.add(p_str)
        added_items.append(item_entry)

    state["folders"] = sorted(list(folders_set))
    state["items"] = existing_items
    _write_json(MATERIALS_FILE, state)

    return {
        "success": True,
        "added_count": len(added_items),
        "total_pool_count": len(existing_items),
        "total_materials": len(existing_items),
        "added_items": added_items,
    }


def auto_create_from_gdrive(
    topic: str = "",
    copywriting: str = "",
    title: str = "",
    target_account_id: str = "",
    material_count: int = 8,
    template_id: str = "ai_speed",
    transition_style: str = "all",
    voice_role_id: str = "",
    media_type: str = "all",
    bgm_dir: str = "",
    schedule: bool = False,
    publish_time: str = "",
) -> dict:
    """
    全自动端到端出片：
    1. 根据选题与文案全盘自主检索并优选 Google Drive 高清素材；
    2. 自动注入 8899 素材池并锁定选型；
    3. 构造智能分镜行并强绑定素材路径；
    4. 一键触发 FastMix 视频合成引擎渲染出片！
    """
    topic_clean = (topic or "").strip()
    copy_clean = (copywriting or "").strip()
    if not topic_clean and not copy_clean:
        return {"success": False, "error": "请提供创作选题或口播文案内容"}

    video_title = (title or "").strip()
    if not video_title:
        # 自主从选题或文案首句生成高质量视频标题
        if topic_clean:
            video_title = topic_clean[:30]
        else:
            first_sent = re.split(r'[，。！？\n]', copy_clean)[0].strip()
            video_title = first_sent[:30] or "云盘实拍视频混剪"

    if not copy_clean:
        copy_clean = f"{video_title}。实地勘测，真实画面，欢迎了解详情。"

    # 1. 全盘智能寻材
    discover_res = auto_discover_gdrive_materials(
        topic=topic_clean,
        copywriting=copy_clean,
        count=max(4, material_count),
        media_type=media_type,
        min_score=0.0,
    )
    if not discover_res.get("success"):
        return discover_res

    discovered_materials = discover_res.get("items") or []
    if not discovered_materials:
        return {"success": False, "error": "在 Google Drive 中未找到任何可用媒体素材"}

    # 2. 注入素材池
    apply_gdrive_materials_to_pool(discovered_materials, clear_existing=False, pool_category="GoogleDrive全盘寻材")

    # 3. 构造出片行
    material_paths = [m["path"] for m in discovered_materials if m.get("path")]
    row = {
        "title": video_title,
        "copywriting": copy_clean,
        "topic": topic_clean or video_title,
        "material_tag": "GoogleDrive全盘寻材",
        "raw": {
            "material_paths": material_paths,
            "material_align": "sentence_slot",
            "auto_discovered": True,
            "gdrive_source": True,
        }
    }

    # 4. 触发 FastMix 渲染
    try:
        import api_matrix_publish
        mix_res = api_matrix_publish.generate_fast_mix(
            rows=[row],
            template_id=template_id or "ai_speed",
            bgm_dir=bgm_dir,
            material_items=discovered_materials,
            schedule=schedule,
            account_ids=[target_account_id] if target_account_id else [],
            publish_time=publish_time,
            transition_style=transition_style or "all",
            voice_role_id=voice_role_id or "",
        )
        return {
            "success": True,
            "auto_create": True,
            "title": video_title,
            "topic": topic_clean,
            "discovered_count": len(discovered_materials),
            "discovered_materials": discovered_materials,
            "mix_result": mix_res,
        }
    except Exception as e:
        return {"success": False, "error": f"合成出片调度失败: {e}"}

