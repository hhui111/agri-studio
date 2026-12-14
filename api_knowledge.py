#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
api_knowledge.py - 8899 工作台纯业务知识库全域管理引擎
==============================================================
核心定位：
1. 知识库是各业务板块的【业务标准、守则红线、认知学习、流程SOP、专题研报、复盘进化】。
2. 彻底剥离所有运行脚本(.py/.sh)、过程审计流水账(07_运行台账、04_运行审计、.log、.jsonl)、截图证据与临时缓存。
3. 严格遵循 UQD 外贸专属资料隔离红线：严禁混入国内三农、土地流转或其它非外贸业务检索。
4. 提供六大核心知识维度索引与毫秒级本地检索，支持 Markdown、Excel(SheetJS)、JSON、PDF、图像全屏零下载直展。
"""

import os
import sys
import json
import mimetypes
from pathlib import Path
from datetime import datetime

# 注入 scripts 目录以便加载通用检索与分类引擎
CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

import importlib
import scripts.query_knowledge as _sqk
importlib.reload(_sqk)

from scripts.query_knowledge import (
    DOCUMENTS_ROOT,
    DEPARTMENT_NAMES,
    DEPARTMENT_METADATA,
    DEPT_ALIASES,
    KNOWLEDGE_DIMENSIONS,
    AGRI_CORE_DEPARTMENTS,
    scan_curated_knowledge,
    search_knowledge,
    get_stats,
    classify_knowledge_dimension,
    extract_doc_title
)


def resolve_safe_doc_path(rel_path: str) -> Path | None:
    """严格校验并解析相对于 DOCUMENTS_ROOT 的文件路径，坚决防御路径穿越与越权读取"""
    if not rel_path:
        return None
    try:
        clean_rel = rel_path.strip().lstrip("/")
        target = (DOCUMENTS_ROOT / clean_rel).resolve()
        doc_root_res = DOCUMENTS_ROOT.resolve()

        # 确保解析后的物理绝对路径严格在 DOCUMENTS_ROOT 范围内
        if doc_root_res not in target.parents and target != doc_root_res:
            return None
        return target
    except Exception:
        return None


def get_departments_overview() -> dict:
    """获取所有业务部门的概览、统计指标及六大知识维度分布"""
    items = scan_curated_knowledge()

    # 统计六大知识维度
    dim_counts = {}
    for it in items:
        dk = it["dimension"]
        dim_counts[dk] = dim_counts.get(dk, 0) + 1

    dimensions_list = []
    for k, meta in KNOWLEDGE_DIMENSIONS.items():
        dimensions_list.append({
            "key": k,
            "name": meta["name"],
            "icon": meta["icon"],
            "desc": meta["desc"],
            "color": meta["color"],
            "bg": meta["bg"],
            "count": dim_counts.get(k, 0)
        })

    # 统计各业务部门纯知识
    dept_stats = get_stats()
    overview = []
    for dept_name, meta in DEPARTMENT_METADATA.items():
        s = dept_stats.get(dept_name, {
            "total_files": 0, "markdown": 0, "json": 0, "office_docs": 0, "media": 0
        })

        # 部门内各维度与二级专业分类细分
        dept_items = [it for it in items if it["dept_raw_folder"] == dept_name or it["department"] == meta["name"]]
        dept_dims = {}
        sub_cats = {}
        for it in dept_items:
            dk = it["dimension"]
            dept_dims[dk] = dept_dims.get(dk, 0) + 1
            sc = it.get("sub_category", "板块总览")
            sub_cats[sc] = sub_cats.get(sc, 0) + 1

        is_core = dept_name in AGRI_CORE_DEPARTMENTS
        overview.append({
            "name": dept_name,
            "display_name": meta["name"],
            "alias": meta["alias"],
            "icon": meta["icon"],
            "tag": meta["tag"],
            "desc": meta["desc"],
            "color": meta["color"],
            "is_agri_core": is_core,
            "stats": s,
            "dimensions": dept_dims,
            "sub_categories": [{"name": sc, "count": cnt} for sc, cnt in sorted(sub_cats.items(), key=lambda x: -x[1])]
        })

    return {
        "success": True,
        "total_curated_docs": len(items),
        "dimensions": dimensions_list,
        "departments": overview
    }


def list_curated_knowledge(
    dept: str = "all",
    dimension: str = "all",
    sub_category: str = "all",
    search: str = "",
    limit: int = 200,
    offset: int = 0
) -> dict:
    """
    按部门、二级专业分类、知识维度及搜索词筛选纯业务知识条目列表
    """
    items = scan_curated_knowledge()
    target_dept_name = DEPT_ALIASES.get(dept.lower()) if dept else "ALL"
    is_foreign_trade_query = dept.lower() in ("ft", "jack", "laow") or "uqd" in search.lower()

    filtered = []
    search_tokens = [s.strip().lower() for s in search.split() if s.strip()]

    for item in items:
        # 1. 部门过滤
        if target_dept_name == "AGRI_CORE":
            if not item.get("is_agri_core") and item.get("dept_raw_folder") not in AGRI_CORE_DEPARTMENTS:
                continue
        elif target_dept_name and target_dept_name != "ALL":
            if item["dept_raw_folder"] != target_dept_name and item["dept_alias"] != dept.lower():
                continue

        # 2. 二级专业分类过滤
        if sub_category and sub_category != "all":
            if item.get("sub_category") != sub_category and item.get("sub_category_raw") != sub_category:
                continue

        # 3. 维度过滤
        if dimension and dimension != "all" and item["dimension"] != dimension:
            continue

        # 4. 严格安全红线隔离：非外贸检索绝不泄漏 UQD 资产
        is_ft_item = "外贸" in item["department"] or "lao w" in item["dept_raw_folder"].lower()
        if not is_ft_item and "uqd" in item["filename"].lower() and not is_foreign_trade_query:
            continue

        # 4. 检索词匹配
        if search_tokens:
            target_str = f"{item['title']} {item['filename']} {item['rel_path']} {item['department']} {item['dimension_name']}".lower()
            if not all(t in target_str for t in search_tokens):
                continue

        filtered.append(item)

    total_filtered = len(filtered)
    paged_items = filtered[offset: offset + limit]

    return {
        "success": True,
        "total_count": total_filtered,
        "offset": offset,
        "limit": limit,
        "items": paged_items
    }


def list_dept_files(dept_name: str, subpath: str = "", file_type: str = "all") -> dict:
    """
    列出指定部门（及子路径）下的文件夹与文件（兼容旧版浏览，但自动过滤运行脚本与日志流水）
    """
    safe_path = resolve_safe_doc_path(f"{dept_name}/{subpath}" if subpath else dept_name)
    if not safe_path or not safe_path.exists() or not safe_path.is_dir():
        return {"success": False, "error": f"目录不存在或访问受限: {dept_name}/{subpath}", "entries": []}

    entries = []
    try:
        from scripts.query_knowledge import EXCLUDE_DIR_PATTERNS, EXCLUDE_EXTENSIONS, KNOWLEDGE_EXTENSIONS, EXCLUDE_FILE_PREFIXES

        for item in sorted(safe_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if item.name.startswith("."):
                continue

            # 过滤排除目录
            if item.is_dir():
                if (
                    item.name.startswith("session-")
                    or item.name.startswith("temp_")
                    or item.name.startswith(".l4_")
                    or any(ex in item.name.lower() for ex in EXCLUDE_DIR_PATTERNS)
                ):
                    continue
            else:
                ext = item.suffix.lower()
                if ext in EXCLUDE_EXTENSIONS or ext not in KNOWLEDGE_EXTENSIONS:
                    continue
                if any(item.name.startswith(p) for p in EXCLUDE_FILE_PREFIXES):
                    continue

            rel_str = str(item.relative_to(DOCUMENTS_ROOT))
            is_dir = item.is_dir()
            ext = item.suffix.lower()

            # 按类型过滤非文件夹项目
            if not is_dir and file_type != "all":
                if file_type == "md" and ext != ".md":
                    continue
                elif file_type == "excel" and ext not in (".xlsx", ".xls", ".csv"):
                    continue
                elif file_type == "json" and ext != ".json":
                    continue
                elif file_type == "media" and ext not in (".png", ".jpg", ".jpeg", ".mp4", ".mp3", ".wav"):
                    continue

            stat = item.stat()
            dim_key, dim_name, dim_icon, dim_color = classify_knowledge_dimension(rel_str, item.name) if not is_dir else ("", "", "", "")
            title = extract_doc_title(item, item.name) if not is_dir else item.name

            entries.append({
                "name": item.name,
                "title": title,
                "rel_path": rel_str,
                "is_dir": is_dir,
                "ext": ext,
                "dimension": dim_key,
                "dimension_name": dim_name,
                "dimension_icon": dim_icon,
                "dimension_color": dim_color,
                "size_bytes": 0 if is_dir else stat.st_size,
                "size_human": "" if is_dir else f"{stat.st_size / 1024:.1f} KB" if stat.st_size < 1024*1024 else f"{stat.st_size / (1024*1024):.1f} MB",
                "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            })

        return {
            "success": True,
            "department": dept_name,
            "subpath": subpath,
            "current_rel_path": str(safe_path.relative_to(DOCUMENTS_ROOT)),
            "total_count": len(entries),
            "entries": entries
        }
    except Exception as e:
        return {"success": False, "error": str(e), "entries": []}


def read_doc_file(rel_path: str) -> dict:
    """
    安全读取知识文件内容，支持文本、表格数据、图片及媒体预览地址生成，附带知识维度元数据
    """
    safe_path = resolve_safe_doc_path(rel_path)
    if not safe_path or not safe_path.exists() or not safe_path.is_file():
        return {"success": False, "error": f"知识文件不存在或超出授权范围: {rel_path}"}

    ext = safe_path.suffix.lower()
    stat = safe_path.stat()
    file_url = f"/knowledge-file/{rel_path.strip().lstrip('/')}"
    dim_key, dim_name, dim_icon, dim_color = classify_knowledge_dimension(rel_path, safe_path.name)
    title = extract_doc_title(safe_path, safe_path.name)

    # 提取所属部门
    top_seg = Path(rel_path).parts[0] if Path(rel_path).parts else "业务统筹"
    dept_meta = DEPARTMENT_METADATA.get(top_seg, {
        "name": "业务统筹", "icon": "🀄", "color": "#3b82f6"
    })

    info = {
        "success": True,
        "title": title,
        "filename": safe_path.name,
        "rel_path": rel_path,
        "ext": ext,
        "dimension": dim_key,
        "dimension_name": dim_name,
        "dimension_icon": dim_icon,
        "dimension_color": dim_color,
        "department": dept_meta["name"],
        "dept_icon": dept_meta["icon"],
        "size_bytes": stat.st_size,
        "size_human": f"{stat.st_size / 1024:.1f} KB" if stat.st_size < 1024*1024 else f"{stat.st_size / (1024*1024):.1f} MB",
        "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
        "file_url": file_url,
    }

    # 1. 纯文本 / Markdown / JSON / CSV
    if ext in (".md", ".txt", ".json", ".csv", ".log", ".yaml", ".yml", ".html"):
        if stat.st_size > 5 * 1024 * 1024:
            return {"success": False, "error": f"文本文件过大 ({stat.st_size / (1024*1024):.1f}MB)，超出浏览器直接渲染阈值"}
        try:
            content = safe_path.read_text(encoding="utf-8", errors="replace")
            info["format"] = "markdown" if ext == ".md" else "json" if ext == ".json" else "text"
            info["content"] = content
            return info
        except Exception as e:
            return {"success": False, "error": f"读取文本失败: {e}"}

    # 2. 电子表格 (.xlsx, .xls) -> 提供直接静态流转给前端 SheetJS
    elif ext in (".xlsx", ".xls"):
        info["format"] = "excel"
        info["content"] = "电子表格已就绪，正在调起 8899 SheetJS 引擎直接解析渲染..."
        return info

    # 3. 图像资产
    elif ext in (".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"):
        info["format"] = "image"
        info["content"] = "图片资产预览"
        return info

    # 4. PDF 报表与方案
    elif ext == ".pdf":
        info["format"] = "pdf"
        info["content"] = "PDF 文档预览"
        return info

    # 5. 音视频资产
    elif ext in (".mp4", ".mov", ".mp3", ".wav"):
        info["format"] = "media"
        info["content"] = "音视频多媒体资产"
        return info

    else:
        info["format"] = "binary"
        info["content"] = f"专有资产: {ext}"
        return info


# =========================================================================
# 权威部委公文与国家标准已核验事实卡 (Tier S Verified Fact Cards) 全域直通检索
# =========================================================================

VERIFIED_REGISTRY_PATH = CURRENT_DIR / "knowledgebase" / "02_content_intelligence" / "verified_knowledge_registry.json"
VERIFIED_CONCERNS_PATH = CURRENT_DIR / "knowledgebase" / "02_content_intelligence" / "verified_concerns"
INDUSTRY_MYTHS_PATH = CURRENT_DIR / "knowledgebase" / "02_content_intelligence" / "industry_myths"


def get_verified_fact_cards(query: str = "", dimension: str = "all", limit: int = 50, offset: int = 0) -> dict:
    """获取通过部委红头文件与国家标准穿透核验的 Tier S 事实卡列表。"""
    cards = []
    if VERIFIED_REGISTRY_PATH.exists():
        try:
            reg = json.loads(VERIFIED_REGISTRY_PATH.read_text(encoding="utf-8"))
            cards = reg.get("all_verified_cards") or []
        except Exception as e:
            print(f"[api_knowledge] 读取核验注册表失败: {e}")

    # 若注册表未存全量，从物理目录加载
    if not cards and VERIFIED_CONCERNS_PATH.exists():
        for p in sorted(VERIFIED_CONCERNS_PATH.glob("*.json")):
            try:
                cards.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception:
                pass

    filtered = []
    q = query.strip().lower()
    for c in cards:
        # 维度过滤
        topic_str = f"{c.get('topic', '')} {c.get('official_authority', '')} {c.get('audience_pain_point', '')}".lower()
        if dimension == "industrial_features":
            if not any(k in topic_str for k in ["农机", "飞防", "设备", "设施", "大棚", "水肥", "灌溉", "机械化", "耕整"]):
                continue
        elif dimension == "policy_timeliness":
            if not any(k in topic_str for k in ["延包", "非农化", "非粮化", "集体经营", "试点", "流转管理办法", "红线", "中办发", "国办", "自然资"]):
                continue
        elif dimension == "seasonal_phenology":
            if not any(k in topic_str for k in ["防灾", "抗旱", "减灾", "物候", "飞防", "节气"]):
                continue

        # 搜索过滤
        if q:
            match_str = f"{c.get('card_id', '')} {c.get('topic', '')} {c.get('official_authority', '')} {c.get('policy_doc_no', '')} {c.get('standard_no', '')} {c.get('audience_pain_point', '')} {c.get('official_fact_verdict', '')}".lower()
            if q not in match_str:
                continue

        filtered.append(c)

    total_matched = len(filtered)
    paged = filtered[offset : offset + limit] if limit > 0 else filtered

    return {
        "success": True,
        "total_cards": len(cards),
        "matched_count": total_matched,
        "offset": offset,
        "limit": limit,
        "dimension": dimension,
        "query": query,
        "cards": paged
    }


def get_industry_myths(query: str = "", limit: int = 50, offset: int = 0) -> dict:
    """获取同行夸大、违规占耕或收益爆雷的行业辟谣与风控预警卡 (作为反面教材与避坑靶标)。"""
    myths = []
    if INDUSTRY_MYTHS_PATH.exists():
        for p in sorted(INDUSTRY_MYTHS_PATH.glob("*.json")):
            try:
                myths.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception:
                pass

    q = query.strip().lower()
    filtered = []
    for m in myths:
        if q:
            match_str = f"{m.get('card_id', '')} {m.get('topic', '')} {m.get('raw_claim', '')} {m.get('audience_pain_point', '')} {m.get('regulatory_redline', '')}".lower()
            if q not in match_str:
                continue
        filtered.append(m)

    total_matched = len(filtered)
    paged = filtered[offset : offset + limit] if limit > 0 else filtered

    return {
        "success": True,
        "total_myths": len(myths),
        "matched_count": total_matched,
        "offset": offset,
        "limit": limit,
        "query": query,
        "cards": paged
    }


def get_fact_card_detail(card_id: str) -> dict:
    """获取指定事实卡或辟谣卡的完整技术细节。"""
    if not card_id:
        return {"success": False, "error": "缺少 card_id"}

    clean_id = card_id.strip()
    if clean_id.startswith("VERIFIED-"):
        target_path = VERIFIED_CONCERNS_PATH / f"{clean_id}.json"
    elif clean_id.startswith("MYTH-"):
        target_path = INDUSTRY_MYTHS_PATH / f"{clean_id}.json"
    else:
        target_path = VERIFIED_CONCERNS_PATH / f"{clean_id}.json"
        if not target_path.exists():
            target_path = INDUSTRY_MYTHS_PATH / f"{clean_id}.json"

    if target_path.exists():
        try:
            card_data = json.loads(target_path.read_text(encoding="utf-8"))
            return {"success": True, "card": card_data}
        except Exception as e:
            return {"success": False, "error": f"解析卡片文件失败: {e}"}

    return {"success": False, "error": f"未找到卡片: {card_id}"}
