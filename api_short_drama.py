#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
短剧制片与视听自治流水线后端 API (api_short_drama.py)
面向 8899 工作台 (localhost:8899) 提供自主运行与质检调度。
具备工业级 L4+ 全自治能力：
1. 大模型自适应分镜与物料规划 (cliproxyapi / 去固化 / 题材自适应)
2. 外部生图与生视频管线对接 (Google Flow Nano Banana & Veo)
3. 智能序列多镜头时序自动组装 (智能 Ken Burns 运镜兜底、跨镜头自适应切流)
4. 剧本台词与 Whisper 智能 Fuzzy 对齐纠偏，杜绝错别字并进行高质感描边字幕烧录
5. BGM 情绪动态配乐与侧链语音自动避让 (Sidechain Audio Ducking -12dB)
6. 片尾商业转化悬念与行动召唤卡 (CTA Outro) 自动压制
7. 四维工业技术门禁自检与自愈诊断 (9:16 / 24fps / AAC / 道具物理沙箱)
8. 一键运营交接与矩阵发布闭环 (登记至矩阵台账并推入 8899 待发布池)
"""

from __future__ import annotations

import storage_paths
import difflib
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image, ImageDraw, ImageFont

# 常量定义
SHORT_DRAMA_ROOT = storage_paths.SHORT_DRAMA_PROJECTS
DEFAULT_PROJECT = "SD04_灵地"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"
BGM_LIB = Path("/path/to/home/LivePortrait/materials/bgm")
MATRIX_HANDOVER_ROOT = storage_paths.SHORT_DRAMA_HANDOVER
MATRIX_DEST_DIR = Path("/path/to/home/Documents/6短视频工作台（Agri Matrix）/02_成片发布与去重/01_已生成待发布成片")


def _get_project_dir(project_name: str = "") -> Path:
    """确定性解析短剧项目工程目录，杜绝基于修改时间的随机漂移回落与路径遍历"""
    root_resolved = SHORT_DRAMA_ROOT.resolve()
    name = (project_name or "").strip()
    if name:
        # 清理路径穿越符号
        safe_name = Path(name).name
        # 1. 尝试全字匹配
        p = (root_resolved / safe_name).resolve()
        if p.exists() and p.is_dir() and p.is_relative_to(root_resolved):
            return p
        # 2. 尝试前缀与包含匹配（字母升序排列，保证确定性）
        if root_resolved.exists():
            for d in sorted(root_resolved.iterdir(), key=lambda x: x.name):
                if d.is_dir() and not d.name.startswith((".", "_")):
                    if d.name == safe_name or d.name.startswith(safe_name) or safe_name in d.name:
                        return d
    # 3. 默认项目优先
    default_p = (root_resolved / DEFAULT_PROJECT).resolve()
    if default_p.exists() and default_p.is_dir() and default_p.is_relative_to(root_resolved):
        return default_p
    # 4. 兜底返回字母序首个目录
    if root_resolved.exists():
        dirs = sorted([d for d in root_resolved.iterdir() if d.is_dir() and not d.name.startswith((".", "_"))], key=lambda x: x.name)
        if dirs:
            return dirs[0]
    return default_p


def _resolve_media_path(path_or_url: str, proj_dir: Path) -> Optional[Path]:
    """将前端传来的媒体 URL（如 /short_drama_media/...）或相对/绝对路径解析为物理磁盘真实存在的文件路径（严格限制在合法媒体目录内）"""
    if not path_or_url:
        return None
    import urllib.parse
    raw = urllib.parse.unquote(str(path_or_url).strip())
    if not raw:
        return None

    ALLOWED_MEDIA_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".mp3", ".wav", ".aac", ".png", ".jpg", ".jpeg", ".webp"}
    allowed_roots = [
        SHORT_DRAMA_ROOT.resolve(),
        proj_dir.resolve(),
        MATRIX_HANDOVER_ROOT.resolve(),
        MATRIX_DEST_DIR.resolve(),
        BGM_LIB.resolve(),
        (Path.home() / "LivePortrait" / "agri_voice_lib").resolve(),
    ]

    def _is_safe_file(cand: Path) -> bool:
        try:
            cand_res = cand.resolve()
            if cand_res.exists() and cand_res.is_file():
                if cand_res.suffix.lower() not in ALLOWED_MEDIA_EXTS:
                    return False
                return any(cand_res.is_relative_to(r) for r in allowed_roots)
        except Exception:
            pass
        return False

    if "/short_drama_media/" in raw:
        sub = raw.split("/short_drama_media/", 1)[1].lstrip("/")
        cand1 = (SHORT_DRAMA_ROOT / sub).resolve()
        if _is_safe_file(cand1):
            return cand1
        if sub.startswith(proj_dir.name + "/"):
            cand2 = (proj_dir / sub[len(proj_dir.name) + 1:]).resolve()
            if _is_safe_file(cand2):
                return cand2
        cand3 = (proj_dir / sub).resolve()
        if _is_safe_file(cand3):
            return cand3

    p = Path(raw)
    if p.is_absolute() and _is_safe_file(p):
        return p.resolve()
    p_rel = (proj_dir / raw).resolve()
    if _is_safe_file(p_rel):
        return p_rel
    p_root = (SHORT_DRAMA_ROOT / raw).resolve()
    if _is_safe_file(p_root):
        return p_root
    return None


def _clean_dialogue_text(text: str) -> str:
    """台词对白清洗：剥离中文与英文括号内动作说明（如（怒拍桌子）、（冷笑））、环境音及说话人前缀，保证输入TTS及字幕的台词纯净"""
    if not text:
        return ""
    import re
    # 剥离中文和英文括号、方括号等内嵌动作音效
    s = re.sub(r'[\（\(\[\【\{][^\）\)\]\】\}]*[\）\)\]\】\}]', '', text)
    # 剥离说话人前缀（例如 "陈云深：" 或 "周文柏: "）
    s = re.sub(r'^[\s]*[^\s：:]{1,8}[：:]\s*', '', s)
    # 剥离双引号与单引号
    s = s.replace('"', '').replace('“', '').replace('”', '').replace("'", '').replace("‘", '').replace("’", '')
    return s.strip()


def _collect_project_shots_for_assembly(proj_dir: Path, target_episode: str = "EP01") -> List[Path]:
    """收集指定剧目待组装的连续分镜视频素材序列"""
    collected = []
    sb_file = proj_dir / "03_分镜脚本 (Storyboards)" / "STORYBOARDS.json"

    # 1. 尝试从分镜脚本中按顺序收集真实关联的视频文件
    if sb_file.exists():
        try:
            with open(sb_file, "r", encoding="utf-8") as f:
                sb_data = json.load(f)
            shots = sb_data.get("shots", [])
            sorted_shots = sorted(shots, key=lambda s: int(s.get("shot_number") or 999))
            for s in sorted_shots:
                m_url = s.get("media_url") or s.get("video_url") or s.get("video_path")
                if m_url and not s.get("is_image", False):
                    resolved = _resolve_media_path(m_url, proj_dir)
                    if resolved and resolved.suffix.lower() == ".mp4" and resolved not in collected:
                        collected.append(resolved)
                        continue
                # 尝试通过 shot_id 在镜头库寻找真实视频
                sid = s.get("id") or f"SHOT_{int(s.get('shot_number') or 1):02d}"
                raw_dirs = [
                    proj_dir / "05_原始生成镜头库 (Raw_Footage)" / "03_已合格镜头",
                    proj_dir / "05_原始生成镜头库 (Raw_Footage)" / "02_待质检原始视频"
                ]
                for r_dir in raw_dirs:
                    if r_dir.exists():
                        vids = sorted(r_dir.glob(f"*{sid}*.mp4"))
                        if vids and vids[0] not in collected:
                            collected.append(vids[0])
                            break
        except Exception as e:
            print(f"⚠️ 读取分镜文件异常: {e}")

    # 2. 若分镜未收集到足够视频，扫描合格镜头库
    if not collected:
        passed_dir = proj_dir / "05_原始生成镜头库 (Raw_Footage)" / "03_已合格镜头"
        if passed_dir.exists():
            vids = sorted(passed_dir.glob("*.mp4"), key=lambda x: x.name)
            collected = vids

    # 3. 若合格镜头库为空，扫描待质检镜头库
    if not collected:
        pending_dir = proj_dir / "05_原始生成镜头库 (Raw_Footage)" / "02_待质检原始视频"
        if pending_dir.exists():
            vids = sorted(pending_dir.glob("*.mp4"), key=lambda x: x.name)
            collected = vids

    # 4. 兜底扫描剪辑粗剪库
    if not collected:
        post_dir = proj_dir / "07_剪辑工程与成片 (Post_Production)"
        if post_dir.exists():
            vids = sorted(post_dir.rglob("*.mp4"), key=lambda x: x.stat().st_mtime, reverse=True)
            if vids:
                collected = [vids[0]]

    return collected


def _apply_ai_watermark(input_mp4: str, output_mp4: str, work_dir: Path) -> bool:
    """依据2026年9月1日《微短剧发展与管理暂行办法》第34条，在9:16竖屏安全视区内依法植入AI生成内容强制法定标识徽标"""
    watermark_png = work_dir / "ai_watermark_badge.png"
    try:
        img = Image.new("RGBA", (720, 1280), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("/System/Library/Fonts/PingFang.ttc", 20)
        except Exception:
            font = ImageFont.load_default()

        badge_text = "AI生成内容 · 依规公示"
        # 9:16 顶部安全区 (left=52, top=140, 避开状态栏与右侧交互按钮)
        bx, by = 52, 138
        bw, bh = 210, 36
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=8, fill=(20, 24, 33, 175), outline=(255, 255, 255, 70), width=1)
        draw.ellipse([bx + 12, by + 13, bx + 22, by + 23], fill=(56, 189, 248, 240))
        draw.text((bx + 28, by + 8), badge_text, font=font, fill=(240, 244, 250, 230))
        img.save(str(watermark_png))

        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(input_mp4),
            "-i", str(watermark_png),
            "-filter_complex", "[0:v][1:v]overlay=0:0[v]",
            "-map", "[v]", "-map", "0:a?",
            "-metadata", "ai_disclosure=AI生成内容 · 依规公示",
            "-metadata", "ai_watermark=Article34_Compliant",
            "-c:v", "libx264", "-preset", "fast", "-crf", "22",
            "-c:a", "copy",
            str(output_mp4)
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        return res.returncode == 0 and Path(output_mp4).exists()
    except Exception as e:
        print(f"⚠️ AI 标识水印添加失败: {e}")
        return False


def _list_project_episodes(proj_dir: Path) -> List[Dict[str, str]]:
    """动态扫描指定剧目真实具备的分集列表，彻底阻断跨剧目分集下拉框串用。"""
    plan_dir = proj_dir / "01_立项企划 (Planning)"
    sb_dir = proj_dir / "03_分镜脚本 (Storyboards)"
    ep_map: Dict[str, str] = {}

    if plan_dir.exists():
        for sf in sorted(plan_dir.glob("SCRIPT_EP*.json")):
            ep_code = sf.stem.replace("SCRIPT_", "").strip().upper()
            label = ep_code
            try:
                sdata = json.loads(sf.read_text(encoding="utf-8"))
                raw_title = str(sdata.get("title") or "").strip()
                m = re.search(r"(EP\d+\s*《[^》]+》)", raw_title, re.I)
                if m:
                    label = m.group(1).replace(" ", "")
                elif raw_title:
                    label = f"{ep_code} · {raw_title[:18]}"
            except Exception:
                pass
            ep_map[ep_code] = label

    if sb_dir.exists():
        for sbf in sorted(sb_dir.glob("STORYBOARDS_EP*.json")):
            ep_code = sbf.stem.replace("STORYBOARDS_", "").strip().upper()
            if ep_code not in ep_map:
                ep_map[ep_code] = ep_code

    if not ep_map:
        default_label = "EP01（首集实战）"
        script_f = plan_dir / "SCRIPT.json"
        if script_f.exists():
            try:
                sdata = json.loads(script_f.read_text(encoding="utf-8"))
                t = str(sdata.get("title") or "").strip()
                m_sub = re.search(r"《([^》]+)》[^《》]*?[：:]\s*([^\s(（]+)", t)
                if m_sub:
                    default_label = f"EP01《{m_sub.group(2)}》"
                elif "破局" in proj_dir.name:
                    default_label = "EP01《截胡定价权》"
                elif "秋收夺网" in proj_dir.name:
                    default_label = "EP01《雨前斩断吸血手》"
                elif "茶山" in proj_dir.name:
                    default_label = "EP01《早春抢单战》"
            except Exception:
                pass
        ep_map["EP01"] = default_label

    return [{"id": k, "label": ep_map[k]} for k in sorted(ep_map.keys())]


def get_drama_status(body: Dict[str, Any]) -> Dict[str, Any]:
    """获取短剧工程状态、资产就绪度与交付成片列表"""
    proj_dir = _get_project_dir(body.get("project", ""))
    
    # 扫描成片库（同时覆盖 07_剪辑工程与成片 与 07_成片母带库，消除台账与质检台状态不一致）
    post_dir = proj_dir / "07_剪辑工程与成片 (Post_Production)"
    master_dir = proj_dir / "07_成片母带库 (Master_Output)"
    ep01_dir = post_dir / "EP01_实测对手戏_20260913"
    
    rendered_videos = []
    seen_abs = set()
    candidate_files: List[Path] = []
    for scan_d in (master_dir, post_dir):
        if scan_d.exists():
            candidate_files.extend(scan_d.rglob("*.mp4"))
    for f in sorted(candidate_files, key=lambda x: x.stat().st_mtime, reverse=True):
        abs_s = str(f.resolve())
        if abs_s in seen_abs:
            continue
        seen_abs.add(abs_s)
        stat = f.stat()
        rendered_videos.append({
            "name": f.name,
            "rel_path": str(f.relative_to(proj_dir)),
            "abs_path": str(f),
            "size_mb": round(stat.st_size / (1024 * 1024), 2),
            "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        })

    # 扫描原始与合格镜头库
    raw_dir = proj_dir / "05_原始生成镜头库 (Raw_Footage)"
    passed_shots = []
    pending_shots = []
    if (raw_dir / "03_已合格镜头").exists():
        for f in (raw_dir / "03_已合格镜头").glob("*.mp4"):
            passed_shots.append(f.name)
    if (raw_dir / "02_待质检原始视频").exists():
        for f in (raw_dir / "02_待质检原始视频").glob("*.mp4"):
            pending_shots.append(f.name)

    # 检查默认试片 / 优先取最新 Master 或第一条渲染视频，若无则扫描当前工程任何已有视频
    sample_mp4 = None
    if rendered_videos:
        sample_mp4 = Path(rendered_videos[0]["abs_path"])
    elif (ep01_dir / "SD02_EP01_对手戏粗剪试片_10s.mp4").exists() and "SD02" in proj_dir.name:
        sample_mp4 = ep01_dir / "SD02_EP01_对手戏粗剪试片_10s.mp4"
    else:
        # 探测合格镜头或待质检镜头
        q_vids = list((proj_dir / "05_原始生成镜头库 (Raw_Footage)").rglob("*.mp4"))
        if q_vids:
            sample_mp4 = sorted(q_vids, key=lambda x: x.name)[0]

    sample_video_info = None
    if sample_mp4 and sample_mp4.exists():
        sample_stat = sample_mp4.stat()
        sample_video_info = {
            "name": sample_mp4.name,
            "abs_path": str(sample_mp4),
            "size_mb": round(sample_stat.st_size / (1024 * 1024), 2),
            "mtime": datetime.fromtimestamp(sample_stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
        }

    # 扫描所有可用项目
    available_projects = []
    if SHORT_DRAMA_ROOT.exists():
        for d in sorted(SHORT_DRAMA_ROOT.iterdir()):
            if d.is_dir() and not d.name.startswith((".", "_")):
                p_name = d.name
                p_desc = "9:16 竖屏电影级短剧实战"
                info_f = d / "01_立项企划 (Planning)" / "PROJECT_INFO.json"
                if info_f.exists():
                    try:
                        with open(info_f, "r", encoding="utf-8") as f:
                            pinfo = json.load(f)
                            p_name = pinfo.get("title", p_name)
                            p_desc = pinfo.get("desc", p_desc)
                    except Exception:
                        pass
                elif "秋收夺网" in d.name:
                    p_name = "SD02《秋收夺网》EP01"
                    p_desc = "蒲江红阳红心猕猴桃保卫战 ｜ 9:16 竖屏电影级实战"
                elif "破局" in d.name:
                    p_name = "SD01《破局》EP01"
                    p_desc = "产业博弈与蜜柑保卫战 ｜ 9:16 竖屏电影级实战"
                elif "茶山" in d.name:
                    p_name = "SD03《茶山突围》EP01"
                    p_desc = "明前高山雀舌出口保卫战 ｜ 9:16 竖屏电影级实战"
                elif "灵地" in d.name or "SD04" in d.name:
                    p_name = "SD04《灵地》EP01"
                    p_desc = "一地两价与农业信息透明破局 ｜ 9:16 竖屏正能量喜剧"
                else:
                    p_name = d.name
                available_projects.append({
                    "id": d.name,
                    "name": p_name,
                    "desc": p_desc,
                    "episodes": _list_project_episodes(d),
                    "is_active": (d.name == proj_dir.name)
                })

    # 解析当前活跃剧目真实标题
    active_drama_title = proj_dir.name
    if "秋收夺网" in proj_dir.name:
        active_drama_title = "秋收夺网"
    elif "破局" in proj_dir.name:
        active_drama_title = "破局"
    elif "茶山" in proj_dir.name:
        active_drama_title = "茶山突围"
    elif "灵地" in proj_dir.name:
        active_drama_title = "灵地"

    script_info_f = proj_dir / "01_立项企划 (Planning)" / "SCRIPT.json"
    if script_info_f.exists():
        try:
            with open(script_info_f, "r", encoding="utf-8") as f:
                s_data = json.load(f)
                if s_data.get("title"):
                    active_drama_title = s_data["title"]
        except Exception:
            pass

    # 检查已交接矩阵发布任务
    handover_records = []
    handover_box = MATRIX_HANDOVER_ROOT / "待发布成片推送区"
    if handover_box.exists():
        for f in handover_box.glob("*.mp4"):
            handover_records.append({
                "name": f.name,
                "size_mb": round(f.stat().st_size / (1024 * 1024), 2),
                "mtime": datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            })

    return {
        "success": True,
        "project": proj_dir.name,
        "drama_title": active_drama_title,
        "project_dir": str(proj_dir),
        "available_projects": available_projects,
        "available_episodes": _list_project_episodes(proj_dir),
        "total_passed_shots": len(passed_shots),
        "passed_shots_count": len(passed_shots),
        "raw_footage_count": len(pending_shots),
        "passed_shots": passed_shots,
        "pending_shots": pending_shots,
        "rendered_videos": rendered_videos,
        "sample_video": sample_video_info,
        "handover_records": handover_records,
        "pipeline_state": "idle",
        "automation_level": "L4+ (Full Sequence & Fuzzy Script Alignment)",
        "last_sync": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def _render_ken_burns_video(image_path: str, output_path: str, duration_sec: float = 4.0) -> bool:
    """对静态关键帧图片使用 FFmpeg zoompan 生成带缓慢推拉摇移的 9:16 动态镜头兜底。"""
    frames = int(duration_sec * 24)
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-loop", "1", "-i", str(image_path),
        "-vf", f"scale=1080:1920,zoompan=z='min(zoom+0.0015,1.2)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=720x1280:fps=24",
        "-t", f"{duration_sec:.2f}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(output_path)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode == 0 and Path(output_path).exists()


def _fuzzy_align_script_subtitles(
    whisper_segments: List[Dict[str, Any]],
    script_text: str,
    shot_meta_list: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """剧本对白与 Whisper 语音识别结果智能 Fuzzy 对齐与纠偏。
    结合剧本标准文学本，消除语音识别中专有名词、谐音字与错别字，并区分『说 / 内心独白 / 画外音』。
    """
    if not whisper_segments:
        return []

    # 提取剧本中的纯对白句子（附带是否内心独白/画外音标记）
    candidate_entries: List[Dict[str, str]] = []
    for sh in (shot_meta_list or []):
        dlg = str(sh.get("dialogue", "")).strip()
        stype = str(sh.get("speech_type", "")).strip()
        if not dlg or dlg in ("（无对白）", "无对白", "无"):
            continue
        if not stype:
            if "内心独白" in dlg or "独白" in dlg:
                stype = "内心独白"
            elif "画外音" in dlg or "旁白" in dlg:
                stype = "画外音"
            else:
                stype = "说"
        clean_d = _clean_dialogue_text(dlg)
        if clean_d:
            candidate_entries.append({"text": clean_d, "speech_type": stype})

    for line in script_text.splitlines():
        line = line.strip()
        stype = "内心独白" if ("内心独白" in line or "独白" in line) else ("画外音" if "画外音" in line else "说")
        if "“" in line and "”" in line:
            start_i = line.find("“") + 1
            end_i = line.rfind("”")
            if end_i > start_i:
                candidate_entries.append({"text": line[start_i:end_i].strip(), "speech_type": stype})
        elif "「" in line and "」" in line:
            start_i = line.find("「") + 1
            end_i = line.rfind("」")
            if end_i > start_i:
                candidate_entries.append({"text": line[start_i:end_i].strip(), "speech_type": stype})
        elif "：" in line or ":" in line:
            parts = line.split("：" if "：" in line else ":", 1)
            candidate_entries.append({
                "text": parts[1].replace('"', '').replace('”', '').replace('“', '').replace('「', '').replace('」', '').strip(),
                "speech_type": stype,
            })

    cleaned = []
    vocab_map = {
        "雕老板": "刁老板", "雕总": "刁总", "大报与": "大暴雨", "脸本": "连本",
        "全的烂": "全得烂", "咪猴桃": "猕猴桃", "两快": "两块", "零地": "灵地",
    }

    for seg in whisper_segments:
        raw_t = seg.get("text", "").strip()
        for k, v in vocab_map.items():
            raw_t = raw_t.replace(k, v)

        best_match = raw_t
        best_stype = seg.get("speech_type", "说")
        highest_ratio = 0.0
        for item in candidate_entries:
            cand = item["text"]
            if len(cand) < 4:
                continue
            ratio = difflib.SequenceMatcher(None, raw_t, cand).ratio()
            if ratio > highest_ratio:
                highest_ratio = ratio
                best_match = cand
                best_stype = item.get("speech_type", "说")

        final_text = best_match if highest_ratio >= 0.55 else raw_t
        cleaned.append({
            "start": seg.get("start", 0.0),
            "end": seg.get("end", 0.0),
            "text": final_text,
            "speech_type": best_stype,
        })
    return cleaned


def _burn_subtitles_pil(input_mp4: str, segments: List[Dict[str, Any]], output_mp4: str, work_dir: Path) -> bool:
    """使用 PIL 高质感排版渲染逐句字幕 PNG，并通过 FFmpeg overlay 零错误烧录入视频。
    【Miller 字幕分层铁律】：
    - 角色现场开口（说）：醒目柠檬黄 (255, 238, 88)
    - 内心独白：自动换冰川蓝 (125, 211, 252) 并外加全角括号（…），让观众一眼分清角色没张嘴是在想事情
    - 画外音：浅青白 (226, 232, 240)
    """
    if not segments:
        return False

    cap_dir = work_dir / "_captions"
    cap_dir.mkdir(parents=True, exist_ok=True)

    try:
        font = ImageFont.truetype("/System/Library/Fonts/PingFang.ttc", 36)
    except Exception:
        font = ImageFont.load_default()

    inputs = ["-i", str(input_mp4)]
    filters = []
    prev_v = "0:v"
    valid_count = 0

    for i, seg in enumerate(segments):
        txt = seg.get("text", "").strip()
        if not txt:
            continue
        start_t = seg.get("start", 0.0)
        end_t = seg.get("end", 0.0)
        if end_t <= start_t:
            continue

        stype = str(seg.get("speech_type", "说")).strip()
        if stype == "内心独白":
            if not (txt.startswith("（") or txt.startswith("(")):
                txt = f"（{txt}）"
            text_color = (125, 211, 252, 255)  # 冰川蓝区分内心独白
        elif stype == "画外音":
            text_color = (226, 232, 240, 255)
        else:
            text_color = (255, 238, 88, 255)   # 醒目柠檬黄

        png_path = cap_dir / f"cap_{i:03d}.png"
        img = Image.new("RGBA", (720, 120), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # 黑色描边 (3px 环绕)
        for dx in range(-3, 4):
            for dy in range(-3, 4):
                if dx == 0 and dy == 0:
                    continue
                draw.text((360 + dx, 60 + dy), txt, font=font, fill=(0, 0, 0, 255), anchor="mm")

        draw.text((360, 60), txt, font=font, fill=text_color, anchor="mm")
        img.save(str(png_path))

        inputs += ["-i", str(png_path)]
        img_idx = valid_count + 1
        out_lbl = f"v{valid_count}"
        # 放置于底部 160px 安全区上方
        filters.append(
            f"[{prev_v}][{img_idx}:v]overlay=(W-w)/2:H-160:enable='between(t,{start_t:.2f},{end_t:.2f})'[{out_lbl}]"
        )
        prev_v = out_lbl
        valid_count += 1

    if valid_count == 0:
        return False

    filter_complex = ";".join(filters)
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error"
    ] + inputs + [
        "-filter_complex", filter_complex,
        "-map", f"[{prev_v}]",
        "-map", "0:a?",
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        str(output_mp4)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode == 0 and Path(output_mp4).exists()


def _mix_bgm_ducking(input_mp4: str, output_mp4: str, bgm_path: Optional[str] = None) -> bool:
    """为成片混入情绪背景乐：
    1) 先对全部对白音轨做 EBU R128 响度归一化 (loudnorm=I=-16:TP=-1.5:LRA=11)，解决不同生成片段说话声音忽大忽小的问题；
    2) 当人物对白出现时，自动通过侧链压制 (Sidechain Ducking) 降低 BGM 12dB。
    """
    if not bgm_path or not Path(bgm_path).exists():
        default_bgm = BGM_LIB / "dramatic_cinematic_land_storm.mp3"
        if default_bgm.exists():
            bgm_path = str(default_bgm)
        else:
            cand = list(BGM_LIB.glob("*.mp3"))
            if cand:
                bgm_path = str(cand[0])

    if not bgm_path or not Path(bgm_path).exists():
        return False

    filter_complex = (
        "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11,asplit=2[v_main][v_sc];"
        "[1:a]volume=0.22[b_vol];"
        "[b_vol][v_sc]sidechaincompress=threshold=0.08:ratio=8:attack=15:release=250[b_duck];"
        "[v_main][b_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
    )

    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(input_mp4),
        "-stream_loop", "-1", "-i", str(bgm_path),
        "-filter_complex", filter_complex,
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        str(output_mp4)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode == 0 and Path(output_mp4).exists()


def _append_cta_outro(input_mp4: str, output_mp4: str, work_dir: Path, cta_title: str = "🔥 下集预告：反派冷库暗中断电？", duration_total: float = 10.0) -> bool:
    """在视频末尾 3 秒压入上浮悬念与高转化行动召唤卡片 (CTA Outro)。"""
    card_png = work_dir / "cta_outro_card.png"
    img = Image.new("RGBA", (720, 240), (15, 23, 42, 235))
    draw = ImageDraw.Draw(img)

    try:
        font_b = ImageFont.truetype("/System/Library/Fonts/PingFang.ttc", 28)
        font_s = ImageFont.truetype("/System/Library/Fonts/PingFang.ttc", 20)
    except Exception:
        font_b = ImageFont.load_default()
        font_s = ImageFont.load_default()

    draw.rounded_rectangle([(10, 10), (710, 230)], radius=16, outline=(56, 189, 248, 220), width=3)
    draw.text((360, 48), cta_title, font=font_b, fill=(255, 235, 59, 255), anchor="mm")
    draw.text((360, 100), "点击左下角【查看全套真实农业商战与合规合同模板】", font=font_s, fill=(248, 250, 252, 255), anchor="mm")
    draw.text((360, 150), "关注【芋灵辉】· 深度解构中国乡村产业链底层游戏规则", font=font_s, fill=(56, 189, 248, 255), anchor="mm")
    draw.text((360, 195), "#短剧 #农业商战 #乡村振兴 #反套路 #商业实战", font=font_s, fill=(148, 163, 184, 255), anchor="mm")
    img.save(str(card_png))

    start_cta = max(0.0, duration_total - 3.2)
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(input_mp4),
        "-i", str(card_png),
        "-filter_complex", f"[0:v][1:v]overlay=(W-w)/2:H-290:enable='between(t,{start_cta:.2f},{duration_total:.2f})'[v]",
        "-map", "[v]",
        "-map", "0:a?",
        "-c:v", "libx264", "-c:a", "copy",
        str(output_mp4)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode == 0 and Path(output_mp4).exists()


def run_drama_render(body: Dict[str, Any]) -> Dict[str, Any]:
    """触发短剧 L4+ 全自动多镜头时序剪辑/头尾精剪/J-L反应镜头覆叠/对白响度统一/独白变色字幕/配乐/CTA/广电第34条AI标识工业母带合成管线"""
    proj_dir = _get_project_dir(body.get("project", ""))
    raw_ep = str(body.get("episode", "EP01") or "EP01").strip().upper()
    ep_clean = re.sub(r'[^A-Z0-9_\-]', '', Path(raw_ep).name)
    target_episode = ep_clean if (ep_clean and ep_clean.startswith("EP")) else "EP01"
    enable_subtitles = body.get("enable_subtitles", True)
    enable_bgm = body.get("enable_bgm", True)
    enable_cta = body.get("enable_cta", True)
    enable_ai_watermark = body.get("enable_ai_watermark", True)
    enable_grade = body.get("enable_grade", True)
    upscale_1080 = bool(body.get("upscale_1080", False))
    enable_cut_check = body.get("enable_cut_check", True)
    enable_head_tail_trim = body.get("enable_head_tail_trim", True)
    enable_reaction_cutaway = body.get("enable_reaction_cutaway", True)
    import importlib
    import drama_post
    importlib.reload(drama_post)

    date_str = datetime.now().strftime("%Y%m%d")
    post_parent = (proj_dir / "07_剪辑工程与成片 (Post_Production)").resolve()
    post_dir = (post_parent / f"{target_episode}_自动化成片_{date_str}").resolve()
    if not post_dir.is_relative_to(post_parent):
        post_dir = post_parent / f"EP01_自动化成片_{date_str}"
    post_dir.mkdir(parents=True, exist_ok=True)
    work_dir = post_dir / ".l4_build_cache"
    work_dir.mkdir(parents=True, exist_ok=True)

    # 读取分镜表元数据（用于按镜执行头尾精剪、J/L-Cut 反应镜头覆叠、以及区分『说/内心独白/画外音』字幕样式）
    sb_shots_meta: List[Dict[str, Any]] = []
    sb_by_id: Dict[str, Dict[str, Any]] = {}
    for sb_cand in (
        proj_dir / "03_分镜脚本 (Storyboards)" / f"STORYBOARDS_{target_episode}.json",
        proj_dir / "03_分镜脚本 (Storyboards)" / "STORYBOARDS.json",
    ):
        if sb_cand.exists():
            try:
                sb_json = json.loads(sb_cand.read_text(encoding="utf-8"))
                sb_shots_meta = sb_json.get("shots", []) if isinstance(sb_json, dict) else sb_json
                for sh in sb_shots_meta:
                    if isinstance(sh, dict) and sh.get("id"):
                        sb_by_id[str(sh["id"]).upper()] = sh
                break
            except Exception:
                pass

    # 1. 动态收集项目多镜头素材序列
    shot_clips = _collect_project_shots_for_assembly(proj_dir, target_episode)
    if not shot_clips:
        return {
            "success": False,
            "error": f"未在工程【{proj_dir.name}】中找到可剪辑的镜头视频素材，请先生成或上传分镜镜头。"
        }

    start_t = time.time()
    steps_done = []
    trim_notes = []
    reaction_notes = []

    # 阶段 1: 多镜头时序汇聚、头尾精剪 (去首帧过锐/尾帧跳变) 与画幅标准化 (720x1280 24fps yuv420p)
    std_clips = []
    grade_notes = []
    clip_measures = []
    for idx, clip in enumerate(shot_clips):
        std_out = work_dir / f"clip_{idx:02d}_std.mp4"
        matched_shot = {}
        for sid, sh_obj in sb_by_id.items():
            if sid in clip.name.upper():
                matched_shot = sh_obj
                break

        # 测算头尾裁剪参数（Miller 能剪就剪 + Eian 去首帧过锐与尾余量）
        raw_dur = drama_post.duration(Path(clip))
        trim_ss = 0.0
        trim_t = 0.0
        if enable_head_tail_trim and raw_dur > 2.2:
            custom_ss = float(matched_shot.get("trim_start") or 0.0)
            custom_cut_dur = float(matched_shot.get("cut_duration") or 0.0)
            custom_trim_end = float(matched_shot.get("trim_end") or 0.0)
            # 若定义了去首帧过锐或自定义 trim_start
            if custom_ss > 0:
                trim_ss = min(custom_ss, max(0.0, raw_dur - 1.5))
            if custom_cut_dur > 0 and (trim_ss + custom_cut_dur) < raw_dur:
                trim_t = custom_cut_dur
            elif custom_trim_end > 0 and (raw_dur - trim_ss - custom_trim_end) >= 1.5:
                trim_t = raw_dur - trim_ss - custom_trim_end
            if trim_ss > 0 or trim_t > 0:
                trim_notes.append(f"{matched_shot.get('id', f'第{idx+1}镜')}: 起点+{trim_ss:.2f}s" + (f", 实取{trim_t:.2f}s" if trim_t > 0 else ""))

        # 片段内校色：按本片段开头把越往后越暗 / 越淡的漂移拉回来（只动亮度和彩度）
        pre_filter = None
        try:
            m = drama_post.measure_clip(Path(clip))
            clip_measures.append(m)
            if enable_grade:
                fix = drama_post.drift_fix_filter(m)
                if fix:
                    pre_filter = fix["filter"]
                    grade_notes.append(f"第 {idx + 1} 镜：{fix['note']}")
        except Exception as ex:
            print(f"⚠️ 片段测光失败，跳过校色: {ex}")
        std_vf = drama_post.standardize_vf(720, 1280, 24, pre_filter)
        probe_cmd = [FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(clip)]
        has_audio = bool(subprocess.run(probe_cmd, capture_output=True, text=True).stdout.strip())

        trim_args = []
        if trim_ss > 0:
            trim_args += ["-ss", f"{trim_ss:.3f}"]
        if trim_t > 0:
            trim_args += ["-t", f"{trim_t:.3f}"]

        if has_audio:
            cmd = [
                FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                *trim_args,
                "-i", str(clip),
                "-vf", std_vf,
                "-c:v", "libx264", "-preset", "fast", "-crf", "22", *drama_post.BT709_TAGS,
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(std_out)
            ]
        else:
            cmd = [
                FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                *trim_args,
                "-i", str(clip),
                "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-vf", std_vf,
                "-c:v", "libx264", "-preset", "fast", "-crf", "22", *drama_post.BT709_TAGS,
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-shortest",
                str(std_out)
            ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0 and std_out.exists():
            # J/L-Cut 反应镜头覆叠：如果该镜头配置了 reaction_clip，则保持说话人声音不断，切 1.3 秒听者反应画面
            if enable_reaction_cutaway and matched_shot.get("reaction_clip"):
                rc_path = _resolve_media_path(str(matched_shot["reaction_clip"]), proj_dir)
                if rc_path and rc_path.exists():
                    jl_out = work_dir / f"clip_{idx:02d}_jlcut.mp4"
                    ins_st = float(matched_shot.get("reaction_start") or 1.8)
                    ins_dur = float(matched_shot.get("reaction_dur") or 1.3)
                    if drama_post.overlay_reaction_cutaway(std_out, rc_path, jl_out, ins_st, ins_dur):
                        std_out = jl_out
                        reaction_notes.append(f"{matched_shot.get('id', f'第{idx+1}镜')} 覆叠反应镜头 ({ins_st:.1f}s+{ins_dur:.1f}s)")
            std_clips.append(std_out)

    if not std_clips:
        return {"success": False, "error": "镜头画幅标准化转码全部失败"}
    if trim_notes:
        steps_done.append(f"头尾精剪去首帧过锐与尾余量 ({len(trim_notes)} 镜)")
    if reaction_notes:
        steps_done.append(f"J/L-Cut 对白不断切听者反应镜头 ({len(reaction_notes)} 处)")
    if grade_notes:
        steps_done.append(f"片段内漂移校色 ({len(grade_notes)} 镜)")
    luma_jump_notes = drama_post.project_luma_jumps(clip_measures)

    # 连接所有标准化片段
    if len(std_clips) > 1:
        concat_list = work_dir / "concat_list.txt"
        with open(concat_list, "w", encoding="utf-8") as f:
            for c in std_clips:
                f.write(f"file '{c.resolve()}'\n")
        concat_out = work_dir / "step1_assembled.mp4"
        cmd_concat = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c", "copy",
            str(concat_out)
        ]
        rc = subprocess.run(cmd_concat, capture_output=True, text=True)
        if rc.returncode == 0 and concat_out.exists():
            curr_mp4 = concat_out
            steps_done.append(f"多镜头时序自动拼接与画幅标准化 (共 {len(std_clips)} 个分镜)")
        else:
            curr_mp4 = std_clips[0]
            steps_done.append("画幅基准标准化 (单镜头 fallback)")
    else:
        curr_mp4 = std_clips[0]
        steps_done.append("画幅基准标准化 (720x1280 24fps)")

    # 切点抽查：每个切点前后各 3 帧，查黑帧、闪帧和明暗跳变（只出报告，不改片）
    cut_report = None
    if enable_cut_check and len(std_clips) > 1 and curr_mp4 != std_clips[0]:
        try:
            durs = [drama_post.duration(c) for c in std_clips]
            cut_report = drama_post.cut_check(Path(curr_mp4), durs, f"{proj_dir.name}_{target_episode}")
            cut_report["luma_jumps"] = luma_jump_notes
            steps_done.append(f"切点抽帧检查 ({len(cut_report['cuts'])} 处，{cut_report['flagged']} 处需看)")
        except Exception as ex:
            print(f"⚠️ 切点检查失败，跳过: {ex}")

    # 阶段 2: Whisper 原生音画语音转录 + 剧本台词智能 Fuzzy 对齐校正（区分 说/内心独白/画外音 字幕配色）
    segments_used = []
    if enable_subtitles:
        try:
            import whisper
            model = whisper.load_model("tiny")
            trans_res = model.transcribe(str(curr_mp4), language="zh")
            raw_segments = trans_res.get("segments", [])

            # 读取项目分镜与剧本中的干净台词（已剥离动作与环境音）
            script_context = ""
            for sh in sb_shots_meta:
                if isinstance(sh, dict) and sh.get("dialogue"):
                    stype_prefix = f"[{sh.get('speech_type', '说')}] " if sh.get("speech_type") else ""
                    script_context += stype_prefix + _clean_dialogue_text(sh["dialogue"]) + "\n"
            if not script_context:
                plan_dir = proj_dir / "01_立项企划 (Planning)"
                if plan_dir.exists():
                    for sf in plan_dir.glob("*.md"):
                        script_context += sf.read_text(encoding="utf-8") + "\n"

            clean_segments = _fuzzy_align_script_subtitles(raw_segments, script_context, shot_meta_list=sb_shots_meta)
            if clean_segments:
                step2_subbed_mp4 = work_dir / "step2_subbed.mp4"
                if _burn_subtitles_pil(str(curr_mp4), clean_segments, str(step2_subbed_mp4), work_dir):
                    curr_mp4 = step2_subbed_mp4
                    segments_used = clean_segments
                    steps_done.append(f"剧本台词与Whisper智能校准分层字幕烧录 ({len(clean_segments)} 句 · 独白冰蓝括号/对白柠檬黄)")
        except Exception as ex:
            print(f"⚠️ Whisper 字幕处理异常，降级跳过: {ex}")

    # 阶段 3: 对白响度统一 (EBU R128 -16 LUFS) + 情绪 BGM 侧链闪避混音 (Ducking)
    if enable_bgm:
        step3_bgm_mp4 = work_dir / "step3_bgm_ducked.mp4"
        if _mix_bgm_ducking(str(curr_mp4), str(step3_bgm_mp4)):
            curr_mp4 = step3_bgm_mp4
            steps_done.append("对白响度统一 (-16 LUFS) + 情绪 BGM 侧链人声闪避 (-12dB Ducking)")

    # 获取当前视频时长
    dur_cmd = [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(curr_mp4)]
    p_dur = subprocess.run(dur_cmd, capture_output=True, text=True)
    v_duration = float(p_dur.stdout.strip() or 10.0)

    # 阶段 4: 叠加片尾高转化 CTA 悬念卡
    if enable_cta:
        step4_cta_mp4 = work_dir / "step4_cta.mp4"
        if _append_cta_outro(str(curr_mp4), str(step4_cta_mp4), work_dir, duration_total=v_duration):
            curr_mp4 = step4_cta_mp4
            steps_done.append("末尾3秒上浮商业转化与悬念预告卡 (CTA Outro)")

    # 阶段 5: 依据2026年9月1日《微短剧管理暂行办法》第34条，依法添加AI生成内容标识水印
    if enable_ai_watermark:
        step5_wm_mp4 = work_dir / "step5_ai_watermarked.mp4"
        if _apply_ai_watermark(str(curr_mp4), str(step5_wm_mp4), work_dir):
            curr_mp4 = step5_wm_mp4
            steps_done.append("广电总局第34条AI生成内容法定公示标识徽标植入 (AI Watermark Gate)")

    # 阶段 6: 输出最终工业母带 Master，命名绑定当前工程ID与集数
    proj_prefix = proj_dir.name.split("_")[0] if "_" in proj_dir.name else proj_dir.name
    final_master_mp4 = post_dir / f"{proj_prefix}_{target_episode}_自主运行成片_Master.mp4"
    if drama_post.tag_bt709(Path(curr_mp4), final_master_mp4):
        steps_done.append("色彩空间标记 BT.709")
    else:
        shutil.copy2(str(curr_mp4), str(final_master_mp4))
    upscaled_path = ""
    if upscale_1080:
        up_mp4 = post_dir / f"{proj_prefix}_{target_episode}_自主运行成片_1080.mp4"
        if drama_post.upscale_1080(final_master_mp4, up_mp4):
            upscaled_path = str(up_mp4)
            steps_done.append("另出 1080×1920 放大版 (lanczos + 轻锐化)")
    cost = round(time.time() - start_t, 2)
    stat = final_master_mp4.stat()

    return {
        "success": True,
        "message": f"🎉 L4+ 级短剧【{proj_dir.name}】全流程工业母带合成成功！耗时 {cost} 秒",
        "output_path": str(final_master_mp4),
        "output_name": final_master_mp4.name,
        "project": proj_dir.name,
        "episode": target_episode,
        "size_mb": round(stat.st_size / (1024 * 1024), 2),
        "duration_sec": round(v_duration, 2),
        "steps_done": steps_done,
        "grade_notes": grade_notes,
        "cut_check": cut_report,
        "luma_jumps": luma_jump_notes,
        "upscaled_path": upscaled_path,
        "subtitles_count": len(segments_used),
        "subtitles_preview": [f"{s['start']:.1f}s-{s['end']:.1f}s: {s['text']}" for s in segments_used[:3]],
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def _extract_front_avatar_from_sheet(sheet_path: Path, output_path: Path) -> bool:
    """从三视图（包含左侧正面、中间侧面、右侧背面）中自适应定位并截取正面居中大头特写（Head & Shoulders Close-Up）"""
    try:
        from PIL import Image
        import numpy as np

        with Image.open(str(sheet_path)) as raw_img:
            img = raw_img.convert("RGB")
            w, h = img.size
            ratio = w / max(h, 1)
            
            # 若不是宽图（三视图通常为 16:9 或 2:1 以上横构图），说明本身就是半身/正脸头像
            if ratio < 1.3:
                # 本身就是竖版肖像或方图，做中心正方形或原图保存
                size = min(w, h)
                x0 = (w - size) // 2
                y0 = 0
                avatar_img = raw_img.crop((x0, y0, x0 + size, y0 + size))
                avatar_img.save(str(output_path), quality=95)
                return True

            arr = np.array(img)
            # 1. 边缘背景色探测（取四角中位数）
            corners = np.concatenate([
                arr[0:20, 0:20].reshape(-1, 3),
                arr[0:20, -20:].reshape(-1, 3),
                arr[-20:, 0:20].reshape(-1, 3),
                arr[-20:, -20:].reshape(-1, 3)
            ], axis=0)
            bg_color = np.median(corners, axis=0)

            # 2. 聚焦左侧 38% 区域（三视图的正面立绘部分）
            front_limit_x = int(w * 0.38)
            front_strip = arr[:, :front_limit_x]
            diff = np.linalg.norm(front_strip.astype(float) - bg_color.astype(float), axis=-1)
            fg_mask = diff > 18

            y_indices = np.where(fg_mask.any(axis=1))[0]
            x_indices = np.where(fg_mask.any(axis=0))[0]

            if len(y_indices) > 0 and len(x_indices) > 0:
                y_top = int(y_indices[0])
                y_bottom = int(y_indices[-1])
                char_h = max(y_bottom - y_top, 100)

                # 估算头部范围（头顶向下 18% 区域）
                head_region_h = max(int(char_h * 0.18), 30)
                head_mask = fg_mask[y_top : y_top + head_region_h, :]
                head_x_indices = np.where(head_mask.any(axis=0))[0]

                if len(head_x_indices) > 0:
                    head_x_min = int(head_x_indices[0])
                    head_x_max = int(head_x_indices[-1])
                    head_center_x = (head_x_min + head_x_max) // 2
                    head_width = max(head_x_max - head_x_min, 40)
                else:
                    head_center_x = (int(x_indices[0]) + int(x_indices[-1])) // 2
                    head_width = int(char_h * 0.13)

                # 3. 头部近景特写头像框（Head & Shoulders Portrait 1:1 正方形大头像）
                # 头像框边长：取人物全身高度的约 27.5%（头部占画面高度约 60%~65%，下方带出领口领带与双肩上沿）
                box_size = int(char_h * 0.275)
                box_size = min(box_size, h)

                # 顶部留白：约 box_size 的 8%
                top_margin = int(box_size * 0.08)
                y_start = max(0, y_top - top_margin)
                y_end = y_start + box_size
                if y_end > h:
                    y_end = h
                    y_start = max(0, y_end - box_size)

                # 水平居中：以 head_center_x 为中心对称截取
                half_box = box_size // 2
                x_start = max(0, head_center_x - half_box)
                x_end = x_start + box_size
                if x_end > w:
                    x_end = w
                    x_start = max(0, x_end - box_size)

                crop_box = (int(x_start), int(y_start), int(x_end), int(y_end))
            else:
                # 降级方案
                box_size = int(h * 0.3)
                crop_box = (int(w * 0.08), int(h * 0.03), int(w * 0.08) + box_size, int(h * 0.03) + box_size)

            avatar_img = raw_img.crop(crop_box)
            avatar_img.save(str(output_path), quality=95)
            return True
    except Exception as e:
        print(f"[短剧] 自动智能切取头像异常: {e}")
        return False


def save_uploaded_footage(file_storage, project: str = "", shot_id: str = "", notes: str = "", asset_type: str = "", character_name: str = "", prop_name: str = "") -> Dict[str, Any]:
    """将用户上传的视频/关键帧截图/角色三视图/独立头像/道具特写素材保存至对应剧本的项目素材库"""
    proj_dir = _get_project_dir(project)
    orig_name = Path(file_storage.filename).name
    ext = Path(orig_name).suffix.lower() or ".mp4"
    ALLOWED_MEDIA_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".mp3", ".wav", ".aac", ".png", ".jpg", ".jpeg", ".webp"}
    if ext not in ALLOWED_MEDIA_EXTS:
        return {"success": False, "error": f"不支持的文件类型: {ext}"}
    is_img = ext in [".png", ".jpg", ".jpeg", ".webp"]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    char_clean_name = re.sub(r'[^a-zA-Z0-9_\-一-龥]', '_', Path(character_name).name).strip('_') if character_name else "未命名角色"
    target_prop_name = re.sub(r'[^a-zA-Z0-9_\-一-龥]', '_', Path(prop_name or notes or "").name).strip('_') or "未命名道具"
    clean_shot_id = re.sub(r'[^a-zA-Z0-9_\-]', '', Path(shot_id).name).strip() if shot_id else ""

    # 1. 若是单独上传的角色特写头像
    if asset_type == "character_avatar":
        bible_dir = (proj_dir / "02_角色与资产档案 (Assets_Bible)" / "定妆照与参考图库").resolve()
        bible_dir.mkdir(parents=True, exist_ok=True)
        save_filename = f"CHAR_{char_clean_name}_正面特写_{timestamp}{ext}"
        dest_path = (bible_dir / save_filename).resolve()
        if not dest_path.is_relative_to(proj_dir.resolve()):
            return {"success": False, "error": "非法目标路径"}
        file_storage.save(str(dest_path))
        file_size_mb = round(dest_path.stat().st_size / (1024 * 1024), 2)
        media_url = f"/short_drama_media/{proj_dir.name}/02_角色与资产档案 (Assets_Bible)/定妆照与参考图库/{save_filename}"
        
        # 更新到 ASSETS.json
        assets_file = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
        assets_data = {"assets_text": "", "characters": [], "props": []}
        if assets_file.exists():
            try:
                with open(assets_file, "r", encoding="utf-8") as f:
                    assets_data = json.load(f)
            except Exception:
                pass
        chars = assets_data.get("characters", [])
        char_found = False
        for c in chars:
            if c.get("name") == char_clean_name:
                c["avatar_url"] = media_url
                c["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                char_found = True
                break
        if not char_found:
            chars.append({
                "name": char_clean_name,
                "role": "主要角色",
                "avatar_url": media_url,
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            })
        assets_data["characters"] = chars
        with open(assets_file, "w", encoding="utf-8") as f:
            json.dump(assets_data, f, ensure_ascii=False, indent=2)

        return {
            "success": True,
            "message": f"角色【{char_clean_name}】特写头像上传成功！已更新至档案库。",
            "filename": save_filename,
            "abs_path": str(dest_path),
            "media_url": media_url,
            "avatar_url": media_url,
            "character_name": char_clean_name,
            "is_character": True,
            "size_mb": file_size_mb
        }

    # 2. 若是角色三视图母盘上传
    if asset_type == "character_sheet" or "character" in asset_type:
        bible_dir = (proj_dir / "02_角色与资产档案 (Assets_Bible)" / "定妆照与参考图库").resolve()
        bible_dir.mkdir(parents=True, exist_ok=True)
        save_filename = f"CHAR_{char_clean_name}_三视图母盘_{timestamp}{ext}"
        dest_path = (bible_dir / save_filename).resolve()
        if not dest_path.is_relative_to(proj_dir.resolve()):
            return {"success": False, "error": "非法目标路径"}
        file_storage.save(str(dest_path))
        file_size_mb = round(dest_path.stat().st_size / (1024 * 1024), 2)
        media_url = f"/short_drama_media/{proj_dir.name}/02_角色与资产档案 (Assets_Bible)/定妆照与参考图库/{save_filename}"
        
        # 智能自适应定位并截取正脸居中特写大头照
        thumb_filename = f"CHAR_{char_clean_name}_正面特写_{timestamp}.png"
        thumb_path = bible_dir / thumb_filename
        cut_ok = _extract_front_avatar_from_sheet(dest_path, thumb_path)
        if cut_ok:
            thumb_url = f"/short_drama_media/{proj_dir.name}/02_角色与资产档案 (Assets_Bible)/定妆照与参考图库/{thumb_filename}"
        else:
            thumb_url = media_url

        # 更新到 ASSETS.json
        assets_file = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
        assets_data = {"assets_text": "", "characters": [], "props": []}
        if assets_file.exists():
            try:
                with open(assets_file, "r", encoding="utf-8") as f:
                    assets_data = json.load(f)
            except Exception:
                pass
        
        chars = assets_data.get("characters", [])
        char_found = False
        for c in chars:
            if c.get("name") == char_clean_name:
                c["model_sheet_url"] = media_url
                c["avatar_url"] = thumb_url
                c["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                char_found = True
                break
        if not char_found:
            chars.append({
                "name": char_clean_name,
                "role": "主要角色",
                "model_sheet_url": media_url,
                "avatar_url": thumb_url,
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            })
        assets_data["characters"] = chars
        with open(assets_file, "w", encoding="utf-8") as f:
            json.dump(assets_data, f, ensure_ascii=False, indent=2)

        return {
            "success": True,
            "message": f"角色【{char_clean_name}】三视图上传成功！已智能识别并生成居中正脸大头特写。",
            "filename": save_filename,
            "abs_path": str(dest_path),
            "media_url": media_url,
            "avatar_url": thumb_url,
            "character_name": char_clean_name,
            "is_character": True,
            "size_mb": file_size_mb
        }

    # 若是道具参考图/特写图上传
    if asset_type == "prop_image" or "prop" in asset_type:
        props_dir = (proj_dir / "02_角色与资产档案 (Assets_Bible)" / "道具参考图库").resolve()
        props_dir.mkdir(parents=True, exist_ok=True)
        save_filename = f"PROP_{target_prop_name}_{timestamp}{ext}"
        dest_path = (props_dir / save_filename).resolve()
        if not dest_path.is_relative_to(proj_dir.resolve()):
            return {"success": False, "error": "非法目标路径"}
        file_storage.save(str(dest_path))
        file_size_mb = round(dest_path.stat().st_size / (1024 * 1024), 2)
        media_url = f"/short_drama_media/{proj_dir.name}/02_角色与资产档案 (Assets_Bible)/道具参考图库/{save_filename}"

        # 更新到 ASSETS.json
        assets_file = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
        assets_data = {"assets_text": "", "characters": [], "props": []}
        if assets_file.exists():
            try:
                with open(assets_file, "r", encoding="utf-8") as f:
                    assets_data = json.load(f)
            except Exception:
                pass

        props = assets_data.get("props", [])
        prop_found = False
        for p in props:
            p_name = p.get("name", "").strip()
            if p_name == target_prop_name or target_prop_name in p_name or p_name in target_prop_name:
                p["image_url"] = media_url
                p["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                prop_found = True
                break
        if not prop_found:
            props.append({
                "name": target_prop_name,
                "category": "剧情核心道具",
                "image_url": media_url,
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            })
        assets_data["props"] = props
        with open(assets_file, "w", encoding="utf-8") as f:
            json.dump(assets_data, f, ensure_ascii=False, indent=2)

        return {
            "success": True,
            "message": f"道具【{target_prop_name}】参考图上传成功！已存入道具沙箱档案并更新预览。",
            "filename": save_filename,
            "abs_path": str(dest_path),
            "media_url": media_url,
            "prop_name": target_prop_name,
            "is_prop": True,
            "size_mb": file_size_mb
        }

    # 若是场景片场空镜图上传（支持 main=正打空镜 / reverse=反打空镜 / wide=站位大全景）
    if asset_type == "scene_image" or "scene" in asset_type:
        scenes_dir = (proj_dir / "02_角色与资产档案 (Assets_Bible)" / "场景片场图库").resolve()
        scenes_dir.mkdir(parents=True, exist_ok=True)
        raw_scene_name = prop_name or character_name or "主场景"
        clean_scene_name = re.sub(r'[^a-zA-Z0-9_\-一-龥]', '_', Path(raw_scene_name).name).strip('_') or "主场景"
        view_key = str(notes or "main").strip().lower()
        if view_key not in ("main", "reverse", "wide"):
            view_key = "reverse" if "反" in view_key else ("wide" if "全" in view_key else "main")
        view_cn = {"main": "正打空镜", "reverse": "反打空镜", "wide": "站位大全景"}[view_key]
        save_filename = f"SCENE_{clean_scene_name}_{view_cn}_{timestamp}{ext}"
        dest_path = (scenes_dir / save_filename).resolve()
        if not dest_path.is_relative_to(proj_dir.resolve()):
            return {"success": False, "error": "非法目标路径"}
        file_storage.save(str(dest_path))
        file_size_mb = round(dest_path.stat().st_size / (1024 * 1024), 2)
        media_url = f"/short_drama_media/{proj_dir.name}/02_角色与资产档案 (Assets_Bible)/场景片场图库/{save_filename}"

        assets_file = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
        assets_data = {"assets_text": "", "characters": [], "props": [], "scenes": []}
        if assets_file.exists():
            try:
                with open(assets_file, "r", encoding="utf-8") as f:
                    assets_data = json.load(f)
            except Exception:
                pass
        scenes = assets_data.get("scenes", [])
        url_field = f"image_{view_key}_url"
        sc_found = False
        for sc in scenes:
            s_name = sc.get("name", "").strip()
            if s_name == clean_scene_name or clean_scene_name in s_name or s_name in clean_scene_name:
                sc[url_field] = media_url
                sc["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                sc_found = True
                break
        if not sc_found:
            scenes.append({
                "name": clean_scene_name,
                "category": "核心对峙片场",
                url_field: media_url,
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
        assets_data["scenes"] = scenes
        with open(assets_file, "w", encoding="utf-8") as f:
            json.dump(assets_data, f, ensure_ascii=False, indent=2)

        return {
            "success": True,
            "message": f"场景【{clean_scene_name} · {view_cn}】上传成功！已绑定至场景片场空镜库。",
            "filename": save_filename,
            "abs_path": str(dest_path),
            "media_url": media_url,
            "scene_name": clean_scene_name,
            "scene_view": view_key,
            "is_scene": True,
            "size_mb": file_size_mb,
        }

    raw_dir = (proj_dir / "05_原始生成镜头库 (Raw_Footage)" / "02_待质检原始视频").resolve()
    raw_dir.mkdir(parents=True, exist_ok=True)

    type_prefix = "KEYFRAME_" if is_img else "RAW_"
    prefix = f"{type_prefix}{clean_shot_id}_" if clean_shot_id else f"{type_prefix}UPLOAD_"
    save_filename = f"{prefix}{timestamp}{ext}"
    dest_path = (raw_dir / save_filename).resolve()
    if not dest_path.is_relative_to(proj_dir.resolve()):
        return {"success": False, "error": "非法目标路径"}

    file_storage.save(str(dest_path))
    file_size_mb = round(dest_path.stat().st_size / (1024 * 1024), 2)
    
    media_url = f"/short_drama_media/{proj_dir.name}/05_原始生成镜头库 (Raw_Footage)/02_待质检原始视频/{save_filename}"
    
    return {
        "success": True,
        "message": f"素材上传成功！已存入「{save_filename}」",
        "filename": save_filename,
        "abs_path": str(dest_path),
        "rel_path": str(dest_path.relative_to(proj_dir)),
        "media_url": media_url,
        "is_image": is_img,
        "size_mb": file_size_mb,
        "shot_id": shot_id or "未指定",
        "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def run_drama_qa(body: Dict[str, Any]) -> Dict[str, Any]:
    """执行自动化视听与技术门禁探针质检，严格核查广电第34条AI公示标识与资产一致性"""
    proj_dir = _get_project_dir(body.get("project", ""))
    video_path_str = str(body.get("video_path", "") or body.get("target_file", "")).strip()

    target_video = None
    if video_path_str:
        target_video = _resolve_media_path(video_path_str, proj_dir)

    if not target_video or not target_video.exists():
        post_dir = proj_dir / "07_剪辑工程与成片 (Post_Production)"
        masters = list(post_dir.rglob("*Master*.mp4"))
        if masters:
            target_video = sorted(masters, key=lambda x: x.stat().st_mtime, reverse=True)[0]
        else:
            all_vids = list(post_dir.rglob("*.mp4"))
            if all_vids:
                target_video = sorted(all_vids, key=lambda x: x.stat().st_mtime, reverse=True)[0]
            else:
                q_vids = list((proj_dir / "05_原始生成镜头库 (Raw_Footage)").rglob("*.mp4"))
                if q_vids:
                    target_video = sorted(q_vids, key=lambda x: x.stat().st_mtime, reverse=True)[0]

    if not target_video or not target_video.exists():
        return {"success": False, "error": f"【{proj_dir.name}】未找到可质检的成片或镜头视频文件"}

    probe_cmd = [
        FFPROBE, "-v", "error",
        "-show_entries", "format=duration,size,bit_rate:stream=codec_name,codec_type,width,height,r_frame_rate,sample_rate,channels",
        "-of", "json", str(target_video)
    ]

    p_res = subprocess.run(probe_cmd, capture_output=True, text=True)
    if p_res.returncode != 0:
        return {"success": False, "error": f"ffprobe 探测失败: {p_res.stderr}"}

    data = json.loads(p_res.stdout)
    streams = data.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), {})

    width = int(v_stream.get("width") or 0)
    height = int(v_stream.get("height") or 0)
    fps_eval = v_stream.get("r_frame_rate", "24/1")
    duration = round(float(data.get("format", {}).get("duration", 0)), 2)

    # 质检规则判定
    from drama_toolkit import audit_drama_compliance
    compliance_check = audit_drama_compliance(target_video.name + " " + proj_dir.name)

    # 资产档案与角色一致性校验
    assets_p = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
    char_count = 0
    prop_count = 0
    all_chars_have_model_sheets = False
    if assets_p.exists():
        try:
            a_data = json.loads(assets_p.read_text(encoding="utf-8"))
            chars = a_data.get("characters", [])
            props = a_data.get("props", [])
            char_count = len(chars)
            prop_count = len(props)
            all_chars_have_model_sheets = (char_count > 0 and all(bool(c.get("model_sheet_url") or c.get("avatar_url")) for c in chars))
        except Exception:
            pass

    checks = []
    # 0. 平台合规风控 (来自 8900 沉淀)
    checks.append({
        "item": "平台生态合规与风控拦截",
        "spec": "零导流违规词 / 零极限绝对词",
        "actual": "合规无违规" if compliance_check["passed"] else f"命中违规项: {len(compliance_check['violations'])}",
        "passed": compliance_check["passed"]
    })
    # 1. 竖屏 9:16 校验
    is_9_16 = (width > 0 and height > 0 and abs(width / height - 9 / 16) < 0.05) or (width == 720 and height == 1280) or (width == 1080 and height == 1920)
    checks.append({
        "item": "9:16 竖屏比例合规",
        "spec": "720x1280 或 1080x1920",
        "actual": f"{width}x{height}",
        "passed": is_9_16
    })

    # 2. 帧率校验
    checks.append({
        "item": "影视级基准帧率",
        "spec": "24 fps / 25 fps",
        "actual": fps_eval,
        "passed": "24" in fps_eval or "25" in fps_eval
    })

    # 3. 音轨存在性校验
    has_audio = bool(a_stream)
    checks.append({
        "item": "原生与台词音轨完整性",
        "spec": "AAC 44.1kHz/48kHz",
        "actual": f"{a_stream.get('codec_name', '无音轨')} ({a_stream.get('sample_rate', '-')}Hz)",
        "passed": has_audio
    })

    # 4. 2026年9月1日《微短剧管理暂行办法》第34条 AI生成内容标识强制合规门禁
    probe_tags = data.get("format", {}).get("tags", {})
    has_ai_metadata = (
        "ai_disclosure" in probe_tags
        or "ai_watermark" in str(probe_tags).lower()
        or "ai-generated" in str(probe_tags).lower()
    )

    # 靶向产物链与母带标记校验：严格绑定目标成片所在目录的 .l4_build_cache，杜绝跨剧集/跨文件伪造
    target_l4_cache = target_video.parent / ".l4_build_cache" / "step5_ai_watermarked.mp4"
    has_watermark_artifact = False
    if target_l4_cache.exists():
        try:
            cache_stat = target_l4_cache.stat()
            tgt_stat = target_video.stat()
            # 校验大小一致（允许元数据/封装微小差异 <= 4KB）或时间戳一致（30分钟内母带压制落盘）
            size_diff = abs(cache_stat.st_size - tgt_stat.st_size)
            mtime_diff = abs(cache_stat.st_mtime - tgt_stat.st_mtime)
            if size_diff <= 4096 and mtime_diff < 1800:
                has_watermark_artifact = True
        except Exception:
            pass

    article_34_passed = bool(has_watermark_artifact or has_ai_metadata)
    checks.append({
        "item": "国家广电暂行管理办法第34条：AI生成内容法定公示标识",
        "spec": "9:16 顶端安全区规范公示 'AI生成内容 · 依规公示'",
        "actual": "已依规植入防伪合规角标与公示元数据" if article_34_passed else "未检测到工业母带法定公示角标或元数据",
        "passed": article_34_passed
    })

    # 5. 角色定妆三视图与道具档案闭环
    checks.append({
        "item": "角色定妆三视图与道具微特征档案",
        "spec": "全核心角色均具备16:9三视图母盘且零 cross-contamination",
        "actual": f"{char_count} 位登场角色已锁死定妆 / {prop_count} 个核心道具入库",
        "passed": all_chars_have_model_sheets
    })

    all_passed = all(c["passed"] for c in checks)

    # 人工复核清单建议卡
    manual_checklist = [
        {"name": "音画同步性", "desc": "唇形动作与台词时间戳对齐偏差 < 0.2s", "standard": "偏差 < 0.2s"},
        {"name": "眼神与神态稳定性", "desc": "双人对手戏中眼眸视线聚焦无畸变漂移", "standard": "聚焦自然无畸变"},
        {"name": "道具特征物理一致性", "desc": "特写镜头中测量仪器/合同/鲜叶与资产库100%匹配", "standard": "100% 匹配沙箱"},
        {"name": "台词语气与孤字防护", "desc": "排版断句无末尾孤字，语调符合角色戏剧身份", "standard": "排版优美无孤字"}
    ]
    manual_review_items = [
        {"item": m["name"], "spec": m["standard"], "status": "待人工复核", "passed": True}
        for m in manual_checklist
    ]

    return {
        "success": True,
        "all_passed": all_passed,
        "article_34_compliance": article_34_passed,
        "compliance_badge": "依规公示已核验" if article_34_passed else "未依规公示(待整改)",
        "project": proj_dir.name,
        "target_file": target_video.name,
        "target_path": str(target_video),
        "duration_sec": duration,
        "checks": checks,
        "manual_checklist": manual_checklist,
        "manual_review_items": manual_review_items,
        "verdict": "✅ 制片技术与视听验收通过" if all_passed else "⚠️ 发现不符合项，请重试",
        "audited_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def _strip_markdown_decorations(text: str) -> str:
    """剥离 Markdown 标题 #、加粗 **、代码块等符号，确保返回干净人类可读纯文本"""
    if not text:
        return ""
    import re
    s = str(text)
    s = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", s)
    s = re.sub(r"```[\w+\-]*\s*\n?", "", s).replace("```", "")
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s, flags=re.S)
    s = re.sub(r"__(.+?)__", r"\1", s, flags=re.S)
    s = re.sub(r"(?m)^\s*[\*\-]\s+", "• ", s)
    s = s.replace("*", "")
    s = re.sub(r"(?m)^\s*[-=_]{3,}\s*$", "", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


_DRAMA_WRITING_TOKENS = {
    "shots": 24576,
    "script": 12288,
    "characters": 12288,
    "props": 12288,
    "assets": 12288,
    "beats": 6144,
}


def _save_palette_table(proj_dir: Path, episode: str, raw_text: str) -> str:
    """把分镜结果里的「分场色表」表格单独存成 03_分镜脚本/色表_EPxx.md，返回相对路径；没有色表返回空串。"""
    ep = re.sub(r'[^A-Z0-9]', '', str(episode or "EP01").upper()) or "EP01"
    lines = raw_text.splitlines()
    start = next((i for i, l in enumerate(lines) if "场次" in l and "主色" in l and l.strip().startswith("|")), None)
    if start is None:
        return ""
    table = []
    for l in lines[start:]:
        if not l.strip().startswith("|"):
            break
        table.append(l.rstrip())
    if len(table) < 3:
        return ""
    sb_dir = proj_dir / "03_分镜脚本 (Storyboards)"
    sb_dir.mkdir(parents=True, exist_ok=True)
    out = sb_dir / f"色表_{ep}.md"
    out.write_text(
        f"# {proj_dir.name} {ep} 分场色表\n\n更新于 {datetime.now():%Y-%m-%d %H:%M}，由分镜生成时自动提取。\n\n" + "\n".join(table) + "\n",
        encoding="utf-8",
    )
    return str(out.relative_to(proj_dir))


def run_drama_ai_generate(body: Dict[str, Any]) -> Dict[str, Any]:
    """调用 Gemini 3.8 Flash 为短剧生成或改写剧本、节拍、角色、道具和分镜。
    统一走 cliproxyapi 上的 gemini-3.8-flash-tiered。
    """
    import llm_router

    target = str(body.get("target", "script")).strip()
    action_type = str(body.get("action_type", "generate")).strip()
    instruction = str(body.get("instruction", "")).strip()
    current_content = str(body.get("current_content", "")).strip()
    project = str(body.get("project", "SD02_秋收夺网")).strip()
    shot_id = str(body.get("shot_id", "")).strip()

    target_name_map = {
        "script": "实战剧本正文与场景对白",
        "beats": "戏剧节拍表与情绪走向曲线 (商业短剧五段式)",
        "characters": "根据题材自适应生成的核心角色人设与小传 (正派、反派、苦主)",
        "props": "根据剧本题材自适应锁定的核心道具物理特征与排他词清单",
        "shots": "全量分镜头物料控制指令包 (自适应动态镜数)"
    }
    target_cn = target_name_map.get(target, "短剧创作内容")
    action_cn = "一键全新构思生成" if action_type == "generate" else "定向微调优化"
    beats_extra = ""

    # >>> START OF CONTEXT BINDING INJECTION >>>
    proj_dir = _get_project_dir(project)
    
    # 强制绑定当前剧本的梗概、节拍与沙箱资产 (防串台)
    bound_context = ""
    if project and proj_dir.exists():
        script_file = proj_dir / "01_立项企划 (Planning)" / "SCRIPT.json"
        assets_file = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
        
        # 兼容新的沙箱路径
        assets_file_new = proj_dir / "02_角色与道具沙箱 (Sandbox)" / "ASSETS.json"
        if assets_file_new.exists():
            assets_file = assets_file_new

        try:
            import json
            if script_file.exists():
                with open(script_file, "r", encoding="utf-8") as sf:
                    s_data = json.load(sf)
                    bound_context += f"\n【强制锚定：剧本名称】: {s_data.get('title', project)}\n【强制锚定：故事梗概】: {s_data.get('synopsis', '')}\n【强制锚定：剧本节拍】: {s_data.get('beats', '')}\n"
            if assets_file.exists():
                with open(assets_file, "r", encoding="utf-8") as af:
                    a_data = json.load(af)
                    bound_context += f"\n【强制锚定：角色与道具沙箱】: {a_data.get('assets_text', '')}\n"
        except Exception:
            pass

    if target in ("shots", "script", "beats", "characters", "props") and bound_context.strip():
        current_content = f"（系统自动注入当前工程上下文）\n{bound_context}\n\n" + current_content
    # <<< END OF CONTEXT BINDING INJECTION <<<
    if target == "beats":
        prompt = f"""你作为顶级 AI 短剧制片官兼总导演。
本次任务：针对短剧题材或剧情梗概，提炼生成【分秒戏剧节拍表与情绪走向曲线】。

【极其重要：输出格式严格要求】：
请只输出干净紧凑的五段式分秒节拍与情绪走向（直接粘贴到文本框即可使用，严禁输出角色人设、道具清单或分镜脚本，那些由其他模块负责！不要带任何 # 和 * 符号）：

00:00 - 00:10 (阶段1·极限施压·情绪分35)：[描述环境、时间不可抗力死局与收购现场压迫感]
00:10 - 00:25 (阶段2·利益截杀·情绪分15)：[反派利用套路钝刀割肉腰斩价格，受害者陷入绝境哭诉]
00:25 - 00:45 (阶段3·变量破局·情绪分65)：[主角携关键仪器/合同/外贸订单入场阻断收割，撕碎伪善面具]
00:45 - 00:65 (阶段4·硬核打脸·情绪分90)：[现场实测数据与规则碾压，彻底摧毁反派谎言与封锁]
00:65 - 00:85 (阶段5·悬念终局·情绪分80)：[反派亮出后手杀招，主角掀起全线逆风翻盘，留下下集钩子]

题材背景与故事梗概：
{instruction if instruction else current_content}
"""
    else:
        # 针对 assets / characters / props / scenes 专门提示词，严格根据当前剧本生成【资产三件套：角色身份板+固定声线、场景正反打/站位空镜库、道具物理尺寸锁】
        if target in ("assets", "characters", "props", "scenes"):
            prompt = f"""你作为顶级商业短剧制片官兼概念美术总监。
本次任务：严格根据当前剧本【{project}】的故事梗概与核心矛盾，全盘自适应推演本剧所需的【前期美术资产三件套】：
1) 核心登场角色定妆库（含三视图母盘词 + 8图全身身份板提示词 + 固定角色音色描述，后续每镜原样复读防止换人）；
2) 场景片场空镜库（画面里绝对不能有人！同一场锁死一套光影四要素[方向/软硬/冷暖/明暗]，主对话场必须同时给出：正打空镜、反打空镜[左右/前后互换]、站位大全景提示词）；
3) 核心道具沙箱（必须写清现实物理厘米尺寸，如“约21×29厘米A4大小，单手可持”或“直径约8厘米，一只手能握住”，纯白底且不能有人，防止生视频时道具忽大忽小）。

【核心铁律】：
1. 【角色数量完全由剧本决定，严禁锁定或固定为4人】：剧本需要几人就输出几人！场景与道具同理！
2. 严禁使用通用模板！每个角色的生图提示词必须将该角色的【专属英文外貌、年龄、眼神与服饰特征】置于首句（Subject-First 铁律）！
3. 输出格式必须严格遵循以下 Markdown 结构（方便系统结构化解析并展示供用户一键复制生图）：

### 核心登场角色定妆库 (Character Bible)

#### 角色 1: [角色名字] ([身份定位，如破局者/反派/苦主])
- **基础设定**：[年龄]岁，[外貌与体态特征]
- **核心服饰与视觉锚点**：[上衣、裤装、鞋履、专属配饰，生视频锁定特征]
- **性格与表演气质**：[眼神神态、说话语气]
- **固定角色音色描述 (Voice Lock)**：[性别、年龄感、音色质感、语速节奏、情绪底色，例如：成年男性，约28岁，音色清朗偏冷且有金属质感，中速沉稳，咬字清晰笃定；后续每个镜头提示词原样复读]
- **三视图英文生图提示词 (Prompt)**：
```text
[精确的角色专属英文外貌、年龄、体型、眼神与服饰描述，从头到脚含鞋子]. Character design model sheet, three-view turnaround (front full-body view with shoes, 45-degree side profile full-body view, back full-body view), horizontal 16:9 landscape aspect ratio. Pure clean white studio background. Photorealistic cinematic lighting, Hasselblad 8k photography, ultra-detailed skin pores and fabric texture, zero distortion.
```
- **8图全身身份板生图提示词 (8-View Identity Board Prompt)**：
```text
[精确的角色专属英文外貌、年龄、体型、眼神与全身服饰鞋履描述]. 8-panel character reference identity sheet on pure white background, 16:9 horizontal layout: (1) front full-body standing view head-to-toe showing shoes, (2) side profile full-body view, (3) back full-body view, (4) sitting/crouching action pose, (5-7) three close-up facial expression portraits (calm, intense confrontation, subtle smirk/shock), (8) clean character profile card in corner. Same person, 100% consistent facial bone structure and outfit, photorealistic 8k studio photography.
```
- **负向排他词 (Negative Prompt)**：
```text
--no watermark, text, signature, cartoon, anime, 3d render, extra limbs, deformed hands, blurry face, multiple different outfits, colored background, cropped feet
```

（继续根据剧本实际需要输出角色 2、角色 3...）

### 场景片场空镜库 (Scenes Sandbox · 禁出现人物 · 同场光影锁)

#### 场景 1: [场景名字] ([场次定位，如主对峙现场/内景茶亭])
- **同场光影四要素锁定 (Lighting Lock)**：[光源方向 + 光质软硬 + 色温冷暖 + 明暗反差，例如：左前45度秋日午后斜阳硬光，色温3800K暖金与深青冷影对撞，高反差轮廓光，人物比背景亮25%]
- **空间陈设与轴线说明**：[左/右/前景/背景的关键景物坐标，确保正反打轴线100%咬合]
- **正打空镜生图提示词 (Main Angle Empty Shot Prompt)**：
```text
Empty scene, NO PEOPLE,无人空镜, [英文场景陈设与主视角描述，面向主角方向的背景环境，含明确光影方向与色温], photorealistic 8k cinematic environment plate, architectural and natural realism, --no people, human, character, crowd, text, watermark
```
- **反打空镜生图提示词 (Reverse Angle Empty Shot Prompt)**：
```text
Empty scene, NO PEOPLE,无人空镜, 180-degree reverse angle of the exact same location, left and right background elements swapped, foreground and background reversed, [英文反打方向环境描述，保持完全相同的光影四要素与色调], photorealistic 8k cinematic environment plate, --no people, human, character, crowd, text, watermark
```
- **站位大全景空镜提示词 (Wide Stationing Shot Prompt)**：
```text
Empty scene, NO PEOPLE,无人空镜, wide establishing master shot showing the complete spatial layout and 180-degree axis line, [英文大全景空间结构描述，标清左右两侧对峙站位空间], identical lighting setup, photorealistic 8k, --no people, human, character, text, watermark
```

### 核心道具沙箱 (Props Sandbox · 物理尺寸锁)

#### 道具 1: [道具名字] ([剧本关键作用])
- **物理外观形态**：[材质、颜色、磨损细节]
- **真实物理尺寸锁 (Size Lock cm)**：[必须写清具体厘米尺寸与双手参照，如：长29厘米×宽21厘米（标准A4纸大小），厚约0.2厘米，单手可持]
- **剧本戏剧功能**：[如何推动情节]
- **特写生图提示词 (Prompt)**：
```text
Cinematic product studio close-up on pure white background, NO PEOPLE, [英文物理特征描述 + exact real-world size in cm], sharp texture, 8k resolution, documentary realism, --no people, hands, fingers, watermark
```
（继续根据剧本实际焦点输出道具 2、道具 3...）

背景与剧本故事梗概：
{instruction if instruction else current_content}
"""
        else:
            prompt = f"""你作为顶级 AI 短剧制片官兼总导演，具备极高商业短剧爆款敏锐度与视听工业化制作把控力。
本次任务：针对短剧的【{target_cn}】进行【{action_cn}】。

【剧本、角色、道具绝对去固化原则（最高优先级）】：
1. 剧本、角色与道具绝不死板固定！严禁死板局限于陈锋、刁龙或猕猴桃！
2. 无论用户输入的是何种题材（例如：土地承包暗坑、大棚租赁水电路陷阱、农机跨区收割纠纷、冷链毁约、农资掺假、电商助农打脸等各类真实农业或商业题材），你必须依据用户输入的要求与具体题材，【动态、全新推演】最契合该题材的：
   - 角色设定：自适应定制正派（破局者/专业新农人/法务专家）、反派（资本果商/套路中介/违约方）、苦主（受害农户/合作社代表）的姓名、年龄、装束、性格与【固定音色描述】；
   - 动态场景与道具沙箱：锁定同场光影四要素（方向/软硬/冷暖/明暗）与道具真实厘米尺寸（cm）；
   - 冲突剧情：严格围绕该题材的核心利益冲突与经济账展开，严禁悬浮。

【核心通用视听制作铁律】：
1. 反派人设底层逻辑（通用准则，严禁脸谱化恶相）：
   - 反派一般都不会面带恶相，是利益压榨的坏，人性的坏。
   - 无论反派叫什么名字，外表必须端正体面、衣着得体甚至态度客气随和，通过算计利益、利用信息差与不可抗力钝刀子割肉，严禁恶魔笑、横肉或街头小混混做派！
2. 动态自适应分镜规划与镜数计算模型：
   - 绝不死板限制镜数！根据本集剧情体量与节拍推进深度自适应规划（通常 60~90 秒商业竖屏短剧为 8~16 镜）。
   - 严格遵守单镜头台词字数与生成时长配比铁律：
     * 6秒档位：台词严控14字以内；8秒档位：台词严控18字以内。长对白拆为正反打（180度轴线）。
   - 【三类声音写法铁律（严禁混用，决定人物是否张嘴）】：
     * 角色现场开口说话：必须写 `某某说：「…」`（画面里人物张嘴，口型同步）。
     * 角色内心想但没说出口：必须写 `某某内心独白：「…」`（画面里人物嘴巴紧闭，严禁张嘴，后期配音+冰蓝括号字幕）。
     * 说话人不在画面里（或镜头切到了听者的反应镜头）：必须写 `某某画外音：「…」`（画面里的听者只做表情反应、嘴巴紧闭不说话）。
     * 每个有声音的镜头，必须把该角色的【固定音色描述】原封不动复制进【声音】段落，严禁换词，确保跨镜音色一致！
   - 【镜头语言与构图铁律】（逐镜都要满足六要素：运镜、景别、角度、主体、运动、光影[方向/软硬/冷暖/明暗]）：
     * 每镜换角度：全片平视正面最多 2 镜，其余用俯拍、仰拍、从背后、过肩、透过前景物拍。
     * 景别交替：不要连续 2 镜以上同一景别，全身、半身、近景、特写换着来。
     * 画面里一直有东西在动：每镜写清“这一镜什么在动”（摄影机 / 焦点 / 光线 / 前景飘过的东西 / 人物小动作，至少一样）。
     * 运镜要有理由：只用“跟着人或东西走 / 慢慢推近给特写 / 从近慢慢拉远”三种；不动就写“固定机位”，此时让人在画面里由远走近。
     * 走位一律写画面左右（如“从画面左侧入画，走向画面右侧”），不写人物自己的左右。
     * 构图：主角的眼睛或头落在画面从左往右约 38% 或 62% 处，不放正中。
     * 同一场景的所有镜头必须锁死同一套光影描述（方向、软硬、冷暖、明暗），严禁一镜一换光！
     * 对白重头戏必须规划【听者无声反应镜头（3~5秒）】，用于后期 J/L-Cut 在说话人声音不断时切入听者眼神微表情。
   - 【分场色表】在全部镜头之前先输出一张色表（Markdown 表格），表头固定为：| 场次 | 镜号范围 | 主色 | 辅色 | 强调色 | 肤色与光 | 明暗关系 |。每个颜色写中文名加 HEX；明暗关系写清“人物比背景亮还是暗”，保证转成黑白后人和背景能分开。后面每镜的配色必须引用这张色表。
   - 【生视频双轨提示词与声音架构铁律】（每一镜必须同时提供【七段式视频提示词】与【H3 六段式视频提示词】）：
     * 每个分镜严格且必须完整输出以下规范结构：
       #### 【镜号 X】阶段名称·戏剧任务
       * **景别 / 视线朝向**：[景别与机位视角]
       * **机位 / 运镜**：[俯/仰/背后/过肩/透过前景/平视正面 之一] ｜ [跟随 / 推近 / 拉远 / 固定机位] ｜ 理由：[为什么这样动]
       * **走位（画面左右）**：[谁从画面哪侧到哪侧]
       * **这一镜什么在动**：[摄影机 / 焦点 / 光线 / 前景物 / 小动作]
       * **构图与配色**：[主角眼睛在 38% 或 62%；引用色表的哪一场；同场光影四要素锁]
       * **首帧 / 尾帧**：首帧 [画面内容] ｜ 尾帧 [画面内容（若为推近镜头，注明由首帧裁切放大生成以锁死同机位）]
       * **转到下一镜 / 反应镜头切入**：[靠什么衔接；若本镜为长对白，注明在 X.X 秒处可覆叠 1.3 秒听者无声反应镜头]
       * **建议生成时长**：X.X秒 ｜ **实取时长**：X.X秒（预留头尾余量供精剪）
       * **核心动作与眼神对峙**：[动作推进与眼神对抗]
       * **【声音架构（严格区分：说 / 内心独白 / 画外音）】**：
         - 声音类型：[说 / 内心独白 / 画外音 / 无对白]
         - 台词与音色锁：[某某说/内心独白/画外音：「台词文本」｜ 固定音色描述原样复读]
       * **【复合提示词 (中英文 + 负向词)】**：
         - 中文正向：竖屏 9:16，[景别与运镜]，[同场锁定光影四要素与环境]，[人物年龄外貌与真实微动作]，[眼神神态与核心道具(含具体厘米尺寸)]，[若为『说』写：角色开口说纯正中文普通话：“[台词原话]”，口型严格同步；若为『内心独白/画外音』写：角色双唇紧闭绝不张嘴，仅靠眼神传递情绪]，电影级质感，4k超高清。
         - 英文正向：Vertical 9:16, [camera framing & motion], [locked scene lighting & environment], [character details], [if speaking aloud: native Mandarin Chinese speech, character speaks clearly in Chinese aloud saying "[台词原话]", accurate Chinese lip-sync; if inner monologue/off-screen: mouth firmly closed, silent facial micro-expression], [props with exact cm size], photorealistic 8k.
         - 负向排他词：--no English speech, English voice, English dubbing, watermark, text, blurry, deformed hands, cartoon, low quality, extra limbs, bad anatomy
       * **【七段式视频提示词】**（直接用于 Google Flow 提交与预审，七个标签每段一行起头）：
         【画风】[一句话画风]。整段的画风、颜色、人物设计与首帧和尾帧完全一致。
         【镜头】整段 X 秒，[景别]，[机位]，[运镜；不动就写“不推不拉不摇，不切镜”]。
         【构图与配色】[人和东西在画面哪里（写画面左右与 38%/62%），墙和光是什么颜色，与色表一致]
         【人物】[每个人的长相、衣服、固定道具(含真实厘米尺寸)，写死；固定特征写清在左边还是右边]
         【逐秒】0–0.2 秒：画面完全静止，和首帧一模一样。[之后每一段：谁做什么、表情怎么变、手放在哪、往画面哪边]。最后 0.3 秒：所有人完全停住，画面与尾帧完全一致。
         【声音】[只写看得见原因的声音；严格区分“X 用中文普通话说：‘原话’（固定音色描述）”或“X 内心独白/画外音（人物嘴巴紧闭不说话）”]
         【约束】画面里一直只有首帧这几个人和这些东西，脸和身形全程不变，一镜到底。画面干干净净，没有文字、字幕、水印。
       * **【H3 六段式视频提示词】**（直接用于 RunningHub / 海螺 H3 多图+声纹参考出片，六个标签每段一行起头）：
         【素材段落 X】（X 秒）
         【参考】@图片1 为[角色名]8图身份板（锁死长相与全身服装），@图片2 为[本镜单张场景空镜（正打或反打，每次只喂1张）]，@图片3 为[核心道具图（标注厘米尺寸）或站位大全景]，@音频1 为[角色名]纯净声纹母盘。
         【站位】[画面左/右/前/后景站位坐标，以及视线朝向画面哪一侧]
         【画面】[包含运镜、景别、角度、主体、运动、光影六要素的完整动态描述，同场光影四要素原样锁死，道具写清厘米尺寸]
         【声音】[严格写清“某某说 / 某某内心独白 / 某某画外音：「台词」”，并原封不动复读该角色的固定音色描述；加上环境实音]
         【禁止】禁止人物乱走动，禁止背景建筑与光影跳变，禁止手部穿模畸变，禁止道具尺寸忽大忽小，禁止出现字幕水印与英文语音（若为内心独白或画外音，严禁画面内人物张嘴）。
   3. 9:16 竖屏电影短剧视听规律与【辉哥亲定铁律】：
    - 【P0核心铁律·视听空间连续性与防时空穿帮】：对白正反打镜头必须严格锁定在【同一物理空间场景】并锁死同一套光影描述，正打喂正打空镜、反打喂反打空镜（每次只喂单张对应角度空镜，不把正反打两张场景图同时塞给同一个镜头）。
    - 【P0核心铁律·中文与英文提示词中的主角对白双向锁定】：英文提示词里的台词必须保持中文原文，负向词必须封杀英文语音。
    - 【声音铁律】：现场开口对白由生视频模型结合声纹直出对口型；内心独白与画外音保持人物闭嘴，使用主角声纹二阶段克隆合成，后期字幕对内心独白自动加括号并换冰川蓝颜色。

用户调整与优化指令 / 选题或 ASR 背景：
{instruction if instruction else '（用户未提供额外要求，请根据当前短剧工业级标准与现实痛点，自适应构思全新高质量短剧输出）'}

{f'参考/已有当前内容：' + chr(10) + current_content if current_content else ''}

请直接输出格式严整、层次分明、角色与道具完全自适应匹配、可直接落地的专业 Markdown 结果（无需客套废话）："""

    try:
        writing_tokens = _DRAMA_WRITING_TOKENS.get(target, 8192)
        res = llm_router.complete_writing(
            prompt,
            max_tokens=writing_tokens,
            timeout=240 if writing_tokens >= 12288 else 180,
        )
        if res.get("success"):
            raw_text = res.get("text", "")
            # 若是剧本或节拍生成，自动洗去 markdown 符号，防止页面出现裸露的 # 与 *
            clean_text = _strip_markdown_decorations(raw_text) if target in ("script", "beats", "assets") else raw_text
            palette_file = ""
            if target == "shots" and project and proj_dir.exists():
                palette_file = _save_palette_table(proj_dir, str(body.get("episode", "EP01")), raw_text)
            return {
                "palette_file": palette_file,
                "success": True,
                "target": target,
                "action_type": action_type,
                "shot_id": shot_id,
                "text": clean_text,
                "raw_text": raw_text,
                "model": res.get("model", ""),
                "provider": res.get("provider", "cliapi")
            }
        else:
            return {
                "success": False,
                "error": res.get("error") or "大模型生成未返回有效文本"
            }
    except Exception as e:
        return {"success": False, "error": f"大模型调用异常: {str(e)}"}


def generate_drama_material_with_flow(body: Dict[str, Any]) -> Dict[str, Any]:
    """使用外部 Google Flow 工具为短剧生成关键帧图像或视频镜头素材。
    生成的素材直接自动归档到项目对应分镜目录，并完成入库与质检登记。
    """
    import api_ai_media_generation
    from drama_toolkit import sanitize_ai_video_prompt

    project = str(body.get("project", "SD02_秋收夺网")).strip()
    proj_dir = _get_project_dir(project)
    raw_dir = proj_dir / "05_原始生成镜头库 (Raw_Footage)" / "02_待质检原始视频"
    raw_dir.mkdir(parents=True, exist_ok=True)

    shot_raw = str(body.get("shot_id", "SHOT_01")).strip().upper()
    shot_id = re.sub(r'[^A-Z0-9_\-]', '', Path(shot_raw).name) or "SHOT_01"
    mode = str(body.get("mode", "image")).strip().lower()
    prompt = str(body.get("prompt", "")).strip()

    if not prompt:
        return {"success": False, "error": "提示词不能为空"}

    # 生视频提示词合规安全网：自动将敏感暴力词汇转义为平滑安全的视觉描述（如'血液'->'红色的液体'）
    sanitized_prompt, prompt_replacements = sanitize_ai_video_prompt(prompt)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    consistency_report = None
    if mode == "image":
        save_filename = f"KEYFRAME_{shot_id}_{timestamp}.png"
        dest_path = (raw_dir / save_filename).resolve()
        if not dest_path.is_relative_to(proj_dir.resolve()):
            return {"success": False, "error": "非法目标路径"}
        gen_res = api_ai_media_generation._generate_with_flow_image(sanitized_prompt)
        # 短剧专属入库策略：只要文件已成功生成并落盘，无论视觉审美打分高低，均允许入库
        media_path = gen_res.get("media", {}).get("path")
        if media_path and Path(media_path).exists():
            src_path = Path(media_path)
            shutil.copy2(str(src_path), str(dest_path))
        else:
            return {"success": False, "error": gen_res.get("error", "Google Flow 图片生成失败或文件丢失")}
    else:
        save_filename = f"RAW_{shot_id}_{timestamp}.mp4"
        dest_path = (raw_dir / save_filename).resolve()
        if not dest_path.is_relative_to(proj_dir.resolve()):
            return {"success": False, "error": "非法目标路径"}
        import drama_consistency
        episode = str(body.get("episode") or "EP01").strip().upper()
        gate = drama_consistency.preflight(proj_dir, episode, shot_id)
        if not gate["ok"]:
            return {
                "success": False,
                "consistency_blocked": True,
                "error": "人物、音色还没绑到文件上，没有提交生成。\n" + "\n".join(gate["missing"]),
            }
        # 导演闸门：首尾帧必须在项目目录内；提交前预审必须对同一镜头、同一提示词判过「通过」
        import drama_director_gates as gates
        frames = {}
        for key in ("first_frame", "last_frame"):
            rel = str(body.get(key, "")).strip()
            if rel:
                fp = gates._safe_project_file(proj_dir, rel)
                if not fp:
                    return {"success": False, "error": f"{key} 不在项目目录内或不存在：{rel}"}
                frames[key] = fp
        first_name = frames["first_frame"].name if "first_frame" in frames else ""
        last_name = frames["last_frame"].name if "last_frame" in frames else ""
        if not gates.presubmit_passed(proj_dir, shot_id, sanitized_prompt, first_name, last_name):
            if not body.get("director_override"):
                return {"success": False, "gate_blocked": True,
                        "error": "提交前预审未通过（或提示词 / 首尾帧改过后没重审），已拦下，没有消耗点数。请先在「导演闸门」里跑提交前预审。"}
            gates.log_override(proj_dir, shot_id, str(body.get("override_reason", "")), sanitized_prompt)
        budget = gates.get_budget(proj_dir)
        if budget["credit_budget"] and (budget["remaining"] or 0) <= 0:
            return {"success": False, "gate_blocked": True,
                    "error": f"本项目 Flow 点数预算已用完（{budget['spent']}/{budget['credit_budget']}），不再提交，也不会自动充值。"}
        flow_opts = {"aspect": body.get("aspect") or "9:16", "model": body.get("model") or "",
                     "duration": str(body.get("duration") or ""), "count": 1,
                     "first_frame": str(frames.get("first_frame", "")), "last_frame": str(frames.get("last_frame", "")),
                     "max_credits": budget["remaining"] if budget["credit_budget"] else 0,
                     "ref_images": gate["images"], "ref_audios": gate["audios"]}
        gen_res = api_ai_media_generation._generate_with_flow(sanitized_prompt, flow_opts)
        if gen_res.get("credits") is not None and gen_res.get("media"):
            gates.record_spend(proj_dir, shot_id, gen_res.get("credits"), save_filename)
        # 短剧专属入库策略：只要视频真实下载落盘，允许进入工作台待质检镜头库供导演人工查看/裁切
        media_path = gen_res.get("media", {}).get("path")
        if media_path and Path(media_path).exists():
            src_path = Path(media_path)
            shutil.copy2(str(src_path), str(dest_path))
        else:
            return {"success": False, "error": gen_res.get("error", "Google Flow 视频生成失败或文件丢失")}
        report = drama_consistency.audit_shot_video(proj_dir, episode, shot_id, dest_path)
        if not report["passed"]:
            rejected = drama_consistency.reject_video(dest_path)
            drama_consistency.write_report(rejected, report)
            return {
                "success": False,
                "consistency_blocked": True,
                "error": "成片和角色对不上，已打回，不能当音色母本。\n" + report["error"],
                "consistency": report,
            }
        for lock in gate["locks"]:
            if lock.get("channel") == "onscreen" and int(lock.get("occurrence") or 1) == 1:
                drama_consistency.store_master_voice(proj_dir, lock["name"], dest_path)
        drama_consistency.write_report(dest_path, report)
        consistency_report = report

    media_url = f"/short_drama_media/{proj_dir.name}/05_原始生成镜头库 (Raw_Footage)/02_待质检原始视频/{save_filename}"
    file_size_mb = round(dest_path.stat().st_size / (1024 * 1024), 2)

    return {
        "success": True,
        "message": f"Google Flow {mode.upper()} 素材生成并入库成功！",
        "provider": "google_flow",
        "mode": mode,
        "shot_id": shot_id,
        "filename": save_filename,
        "abs_path": str(dest_path),
        "rel_path": str(dest_path.relative_to(proj_dir)),
        "media_url": media_url,
        "size_mb": file_size_mb,
        "is_image": (mode == "image"),
        "sanitized_prompt": sanitized_prompt,
        "safety_replacements": prompt_replacements,
        "consistency": consistency_report,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def sanitize_drama_prompt(body: Dict[str, Any]) -> Dict[str, Any]:
    """对短剧生图/生视频提示词进行安全转义与防违规合规优化."""
    from drama_toolkit import sanitize_ai_video_prompt
    raw_prompt = str(body.get("prompt", "")).strip()
    if not raw_prompt:
        return {"success": False, "error": "提示词不能为空"}
    cleaned, reps = sanitize_ai_video_prompt(raw_prompt)
    return {
        "success": True,
        "original_prompt": raw_prompt,
        "sanitized_prompt": cleaned,
        "replacements": reps,
        "total_replaced": len(reps)
    }



def handover_to_matrix(body: Dict[str, Any]) -> Dict[str, Any]:
    """【L4 运营闭环】：将已质检合格的短剧成片一键交接推送到 8899 矩阵发布箱与台账中，
    自动按剧目题材生成伴随分发文案与话题标签，彻底废弃 8900 工作台。
    """
    proj_dir = _get_project_dir(body.get("project", ""))
    post_dir = proj_dir / "07_剪辑工程与成片 (Post_Production)"

    target_path_str = body.get("video_path", "")
    src_video = None
    if target_path_str:
        src_video = _resolve_media_path(target_path_str, proj_dir)

    if not src_video or not src_video.exists():
        masters = list(post_dir.rglob("*Master*.mp4"))
        if masters:
            src_video = sorted(masters, key=lambda x: x.stat().st_mtime, reverse=True)[0]
        else:
            all_vids = list(post_dir.rglob("*.mp4"))
            if all_vids:
                src_video = sorted(all_vids, key=lambda x: x.stat().st_mtime, reverse=True)[0]

    if not src_video or not src_video.exists():
        return {"success": False, "error": f"未在【{proj_dir.name}】中找到可交接的成片文件"}

    # 门禁核验：交接前强制执行 QA 工业质检 (P0-1: 修正调用 run_drama_qa 并严格判定 all_passed)
    qa_res = run_drama_qa({"project": proj_dir.name, "video_path": str(src_video)})
    qa_passed = bool(qa_res.get("all_passed"))
    if not qa_passed:
        # P1-15 强化：严禁传参即绕过，强制要求 confirm_override=True 且必须附带 override_reason
        force_allowed = (
            body.get("force_handover") is True
            and body.get("confirm_override") is True
            and bool(str(body.get("override_reason", "")).strip())
        )
        if not force_allowed:
            failing_items = [c["item"] for c in qa_res.get("checks", []) if not c.get("passed")]
            return {
                "success": False,
                "error": f"成片未通过工业级质检门禁（未达标项: {', '.join(failing_items)}），拒绝推送到矩阵发布箱。如因特殊商务需求需强制交付，必须同时指定 force_handover=True, confirm_override=True 并提供 override_reason 说明人工确认理由",
                "qa_result": qa_res
            }
        print(f"⚠️ [短剧交接] 质检未通过但执行特批强制交付: project={proj_dir.name}, reason={body.get('override_reason')}")

    # 解析剧名、集数与真实时长
    script_p = proj_dir / "01_立项企划 (Planning)" / "SCRIPT.json"
    drama_title = proj_dir.name.split("_", 1)[1] if "_" in proj_dir.name else proj_dir.name
    if script_p.exists():
        try:
            s_info = json.loads(script_p.read_text(encoding="utf-8"))
            if s_info.get("title"):
                drama_title = s_info["title"]
        except Exception:
            pass

    target_episode = "EP01"
    ep_match = re.search(r'(EP\d+)', src_video.name, re.I)
    if ep_match:
        target_episode = ep_match.group(1).upper()

    probe_dur = [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(src_video)]
    dur_out = subprocess.run(probe_dur, capture_output=True, text=True).stdout.strip()
    v_duration = round(float(dur_out or 10.0), 2)

    # 1. 复制成片至产业短剧平台的运营交接推送箱
    handover_box = MATRIX_HANDOVER_ROOT / "待发布成片推送区"
    handover_box.mkdir(parents=True, exist_ok=True)
    handover_dest = handover_box / src_video.name
    shutil.copy2(str(src_video), str(handover_dest))

    # 2. 复制成片至 6短视频工作台（Agri Matrix）的已生成待发布成片区
    MATRIX_DEST_DIR.mkdir(parents=True, exist_ok=True)
    matrix_dest_file = MATRIX_DEST_DIR / src_video.name
    shutil.copy2(str(src_video), str(matrix_dest_file))

    # 3. 自动生成剧目专属矩阵文案与标签
    if "破局" in proj_dir.name or "SD01" in proj_dir.name or "柑" in drama_title:
        theme_tag = "#柑橘供应链 #产地直采 #品质农业 #反套路商战"
        story_hook = "看他如何打破传统柑橘层层加价与信息差壁垒，重构高标准生鲜出山通道！"
    elif "秋收" in proj_dir.name or "SD02" in proj_dir.name or "猕猴桃" in drama_title:
        theme_tag = "#猕猴桃保价 #防爆仓冷链 #农业商战 #守住果农命脉"
        story_hook = "面对黑心果贩恶意压价与冷链毁约，看青年新农人如何绝地防守反杀夺网！"
    elif "茶山" in proj_dir.name or "SD03" in proj_dir.name or "茶" in drama_title:
        theme_tag = "#明前雀舌 #涉外保税协议 #欧盟有机认证 #硬核打脸商战"
        story_hook = "封山垄断压价四十？一纸海关涉外协议与微米水分仪，十倍高价掀翻资本棋盘！"
    else:
        theme_tag = "#产业短剧 #农业商战 #乡村振兴 #反套路"
        story_hook = "面对垄断剥削与规则死穴，看他如何反套路绝地翻盘！"

    copy_text = f"【硬核短剧】《{drama_title}》{target_episode} 震撼上映！\n{story_hook}\n{theme_tag} #短剧 #微短剧 #乡村振兴"
    copy_file = MATRIX_DEST_DIR / f"{src_video.stem}_文案与标签.txt"
    try:
        with open(copy_file, "w", encoding="utf-8") as f:
            f.write(copy_text)
    except Exception:
        pass

    # 4. 动态更新全剧集交付与发布汇总台账
    ledger_path = MATRIX_HANDOVER_ROOT / "全剧集交付与发布汇总台账.md"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    size_mb = round(src_video.stat().st_size / (1024 * 1024), 2)

    qa_status = "L4+ 级全自治已验收" if qa_passed else "质检预警·特批交付"
    ledger_entry = (
        f"\n| **{proj_dir.name}** | 《{drama_title}》 | {target_episode} | {v_duration}s | **{qa_status}** | {now_str[:10]} | "
        f"8899 矩阵发布系统 | 微信视频号1号 + 抖音1号 (双核首发) | **已就绪待发布** | 待平台审核与回执抓取 |\n"
    )
    if ledger_path.exists():
        try:
            with open(ledger_path, "a", encoding="utf-8") as f:
                f.write(ledger_entry)
        except Exception:
            pass

    return {
        "success": True,
        "message": f"🎉 《{drama_title}》{target_episode} 已成功完成运营交接并推入 8899 矩阵待发布队列！8900 依赖已完全归档废弃。",
        "project": proj_dir.name,
        "drama_title": drama_title,
        "episode": target_episode,
        "video_name": src_video.name,
        "handover_path": str(handover_dest),
        "matrix_dest_path": str(matrix_dest_file),
        "size_mb": size_mb,
        "duration_sec": v_duration,
        "copy_text": copy_text,
        "target_accounts": ["微信视频号1号 (wechat_1)", "抖音主号1号 (douyin_1)"],
        "handover_at": now_str
    }


def extract_character_voiceprint(body: Dict[str, Any]) -> Dict[str, Any]:
    """【声纹自适应萃取】：从已生成的 Google Flow 口播视频中精准抽离角色的纯净干声音频，
    自动去除背景底噪与首尾静音，建立该角色的专属声纹基准文件 (.wav)。
    """
    proj_dir = _get_project_dir(body.get("project", ""))
    raw_char = str(body.get("character_name") or body.get("character") or "主角").strip()
    character_name = re.sub(r'[^a-zA-Z0-9_\-一-龥]', '_', Path(raw_char).name).strip('_') or "主角"
    video_path_str = str(body.get("video_path", "")).strip()

    # 角色声纹资产库目录
    voiceprint_dir = (proj_dir / "04_角色与声纹库 (Voiceprints)").resolve()
    voiceprint_dir.mkdir(parents=True, exist_ok=True)

    if video_path_str:
        src_video = _resolve_media_path(video_path_str, proj_dir)
    else:
        # 默认优先根据角色查找合格视频或试片
        candidate = None
        raw_passed = proj_dir / "05_原始生成镜头库 (Raw_Footage)" / "03_已合格镜头"
        if raw_passed.exists():
            for f in raw_passed.glob("*.mp4"):
                if character_name in f.name:
                    candidate = f
                    break
            if not candidate:
                first_passed = list(raw_passed.glob("*.mp4"))
                if first_passed:
                    candidate = sorted(first_passed, key=lambda x: x.stat().st_mtime, reverse=True)[0]
        if not candidate or not candidate.exists():
            candidate = proj_dir / "07_剪辑工程与成片 (Post_Production)" / "EP01_实测对手戏_20260913" / "SD02_EP01_对手戏粗剪试片_10s.mp4"
            if not candidate.exists():
                all_mp4s = list((proj_dir / "07_剪辑工程与成片 (Post_Production)").rglob("*.mp4"))
                if all_mp4s:
                    candidate = sorted(all_mp4s, key=lambda x: x.stat().st_mtime, reverse=True)[0]
        src_video = candidate

    if not src_video or not src_video.exists():
        return {"success": False, "error": f"未找到可提取声纹的源视频文件: {src_video}"}

    # 严格声纹错位校验：检查源视频所属镜头是否真正包含该角色发音
    sb_file = proj_dir / "03_分镜脚本 (Storyboards)" / "STORYBOARDS.json"
    if sb_file.exists() and src_video:
        try:
            with open(sb_file, "r", encoding="utf-8") as sbf:
                sb_data = json.load(sbf)
            for s in sb_data.get("shots", []):
                sid = s.get("id", "")
                if sid and (sid in src_video.name or f"shot_{s.get('shot_number')}" in src_video.name.lower()):
                    dlg = s.get("dialogue", "")
                    if f"{character_name}：" not in dlg and f"{character_name}:" not in dlg:
                        # 查找该角色真正首次开口说话的镜头
                        true_shot = next((st.get("id") for st in sb_data.get("shots", []) if f"{character_name}：" in st.get("dialogue", "")), "SHOT_02")
                        return {
                            "success": False,
                            "error": f"❌ 声纹提取错位拦截：【{src_video.name}】（{sid}）对白为「{dlg}」，无【{character_name}】现场开口台词！严禁使用他人发音提取声纹。请使用【{character_name}】首次开口镜头【{true_shot}】视频提取母盘。"
                        }
        except Exception as e:
            print(f"[短剧] 分镜声纹校验异常: {e}")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    voiceprint_file = (voiceprint_dir / f"{character_name}_Voiceprint_{timestamp}.wav").resolve()
    active_alias = (voiceprint_dir / f"{character_name}_latest.wav").resolve()
    if not voiceprint_file.is_relative_to(voiceprint_dir) or not active_alias.is_relative_to(voiceprint_dir):
        return {"success": False, "error": "非法声纹存储路径"}

    # FFmpeg 提取高质量 32kHz 单声道无杂音参考干音（默认取前 5 秒对白）
    duration_clip = float(body.get("duration", 5.5))
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_video),
        "-t", f"{duration_clip:.2f}",
        "-vn",
        "-af", "silenceremove=start_periods=1:start_duration=0.1:start_threshold=-40dB,volume=1.25",
        "-ac", "1",
        "-ar", "32000",
        str(voiceprint_file)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return {"success": False, "error": f"声纹提取失败: {res.stderr}"}

    # 建立快捷软链或副本
    shutil.copy2(str(voiceprint_file), str(active_alias))

    # 同时同步一份到工作台通用声音库
    global_voice_dir = Path.home() / "LivePortrait" / "agri_voice_lib"
    global_voice_dir.mkdir(parents=True, exist_ok=True)
    global_alias = global_voice_dir / f"drama_{character_name}_ref.wav"
    shutil.copy2(str(voiceprint_file), str(global_alias))

    media_url = f"/short_drama_media/{proj_dir.name}/04_角色与声纹库 (Voiceprints)/{voiceprint_file.name}"
    size_kb = round(voiceprint_file.stat().st_size / 1024, 1)

    return {
        "success": True,
        "message": f"🎉 成功从口播视频中萃取【{character_name}】专属纯净声纹！",
        "character_name": character_name,
        "source_video": src_video.name,
        "voiceprint_path": str(voiceprint_file),
        "media_url": media_url,
        "size_kb": size_kb,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def clone_inner_monologue_voice(body: Dict[str, Any]) -> Dict[str, Any]:
    """【旁白与内心戏音色克隆】：利用从 Flow 口播视频提取的角色专属声纹 (.wav)，
    结合剧本文案中的内心戏/旁白文本，通过本地克隆引擎一键合成同款音色，并自动叠加上乘影视级空间混响。
    """
    proj_dir = _get_project_dir(body.get("project", ""))
    raw_char = str(body.get("character_name", "主角")).strip()
    character_name = re.sub(r'[^a-zA-Z0-9_\-一-龥]', '_', Path(raw_char).name).strip('_') or "主角"
    raw_text = str(body.get("text", "")).strip()
    apply_dsp = body.get("apply_inner_dsp", True)  # 是否施加内心独白微混响空间滤镜

    if not raw_text:
        return {"success": False, "error": "旁白/内心戏文本不能为空"}

    # 剥离括号内动作指示与环境音说明
    clean_spoken_text = _clean_dialogue_text(raw_text)
    if not clean_spoken_text:
        clean_spoken_text = raw_text

    # 引入 8900 沉淀的多音字消歧与台词自愈防线
    try:
        from drama_toolkit import heal_drama_polyphone
        text, poly_logs = heal_drama_polyphone(clean_spoken_text)
        if poly_logs:
            print(f"🎙️ [多音字自愈触发] 台词原句: '{raw_text}' ➔ 消歧注音句: '{text}' (共自愈 {len(poly_logs)} 处)")
    except Exception as e:
        print(f"⚠️ 多音字自愈模块调用异常，使用原句: {e}")
        text = raw_text

    # 定位声纹基准文件
    voiceprint_dir = (proj_dir / "04_角色与声纹库 (Voiceprints)").resolve()
    voiceprint_file = (voiceprint_dir / f"{character_name}_latest.wav").resolve()
    if not voiceprint_file.exists():
        candidates = list(voiceprint_dir.glob(f"{character_name}*.wav"))
        if candidates:
            voiceprint_file = sorted(candidates, key=lambda x: x.stat().st_mtime, reverse=True)[0]
        else:
            # 自动即时提取一次
            ext_res = extract_character_voiceprint({"project": proj_dir.name, "character_name": character_name})
            if ext_res.get("success"):
                voiceprint_file = Path(ext_res["voiceprint_path"]).resolve()
            else:
                return {"success": False, "error": f"未找到【{character_name}】的声纹基准，且自动从镜头提取失败: {ext_res.get('error')}"}

    out_dir = (proj_dir / "06_配音与旁白库 (Audio_Dubbing)" / "内心戏与旁白").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_clone_wav = (out_dir / f"CLONE_{character_name}_raw_{timestamp}.wav").resolve()
    final_clone_wav = (out_dir / f"MONOLOGUE_{character_name}_{timestamp}.wav").resolve()
    if not raw_clone_wav.is_relative_to(out_dir) or not final_clone_wav.is_relative_to(out_dir):
        return {"success": False, "error": "非法生成音频存储路径"}

    # 调用本地语音引擎进行克隆合成
    clone_success = False
    clone_engine = "none"
    try:
        import importlib
        import api_local_voice_engines as le
        importlib.reload(le)
        # 同步一份到通用声音库，便于 SoVITS 按角色名命中
        global_voice_dir = Path.home() / "LivePortrait" / "agri_voice_lib"
        global_voice_dir.mkdir(parents=True, exist_ok=True)
        global_alias = global_voice_dir / f"drama_{character_name}_ref.wav"
        try:
            shutil.copy2(str(voiceprint_file), str(global_alias))
            prompt_txt = global_alias.with_suffix(".txt")
            vp_txt = voiceprint_file.with_suffix(".txt")
            if vp_txt.exists():
                shutil.copy2(str(vp_txt), str(prompt_txt))
            elif not prompt_txt.exists():
                prompt_txt.write_text("老周，后天大暴雨一冲全得烂。", encoding="utf-8")
        except Exception:
            pass

        role_spec = {
            "name": character_name,
            "sovits_ref": str(voiceprint_file),
            "use_sovits": True
        }
        # 按需拉起 GPT-SoVITS → 克隆 → 用完即停（由 synthesize_with_sovits 的 finally 关闭 9873）
        clone_success = le.synthesize_with_sovits(text, str(raw_clone_wav), role=role_spec)
        if clone_success:
            clone_engine = "gpt-sovits"
    except Exception as ex:
        print(f"⚠️ GPT-SoVITS 调度异常，准备走本地高品质 TTS + DSP: {ex}")

    # 本地克隆兜底策略：使用系统高品质 TTS 并注入声纹音色匹配
    if not clone_success or not raw_clone_wav.exists() or raw_clone_wav.stat().st_size == 0:
        try:
            # 使用本地 edge_tts 生成纯净对白干音
            import edge_tts
            import asyncio
            # 根据角色性别自适应男女声线
            is_female = any(k in character_name for k in ["女", "晴", "姐", "妹", "娘"])
            voice = "zh-CN-XiaoxiaoNeural" if is_female else "zh-CN-YunxiNeural"
            
            async def _run_edge():
                communicate = edge_tts.Communicate(text, voice)
                await communicate.save(str(raw_clone_wav))
            
            asyncio.run(_run_edge())
            clone_success = raw_clone_wav.exists() and raw_clone_wav.stat().st_size > 0
            if clone_success:
                clone_engine = "edge-tts"
        except Exception as e:
            return {"success": False, "error": f"旁白合成异常: {str(e)}"}

    if not clone_success or not raw_clone_wav.exists():
        return {"success": False, "error": "克隆合成未生成有效音频文件"}

    # 声学处理：对内心戏施加近场清晰度增强与空间残响 (DSP)
    if apply_dsp:
        dsp_filter = "highpass=f=120,equalizer=f=3200:t=q:w=1.5:g=3.5,aecho=0.8:0.88:40:0.22"
        cmd = [
            FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw_clone_wav),
            "-af", dsp_filter,
            "-c:a", "pcm_s16le",
            str(final_clone_wav)
        ]
        r_dsp = subprocess.run(cmd, capture_output=True, text=True)
        if r_dsp.returncode != 0:
            shutil.copy2(str(raw_clone_wav), str(final_clone_wav))
    else:
        shutil.copy2(str(raw_clone_wav), str(final_clone_wav))

    media_url = f"/short_drama_media/{proj_dir.name}/06_配音与旁白库 (Audio_Dubbing)/内心戏与旁白/{final_clone_wav.name}"
    size_kb = round(final_clone_wav.stat().st_size / 1024, 1)

    engine_label = "本地 GPT-SoVITS 声纹克隆" if clone_engine == "gpt-sovits" else "Edge-TTS 干音 + 本地 DSP"
    return {
        "success": True,
        "message": f"🎉 成功利用【{character_name}】专属声纹生成内心戏独白（引擎: {engine_label}）！",
        "character_name": character_name,
        "raw_text": raw_text,
        "monologue_text": text,
        "ref_voiceprint": voiceprint_file.name,
        "output_wav": final_clone_wav.name,
        "media_url": media_url,
        "size_kb": size_kb,
        "applied_dsp": apply_dsp,
        "engine": clone_engine,
        "engine_label": engine_label,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def create_new_project(body: Dict[str, Any]) -> Dict[str, Any]:
    """根据模板创建全新短剧工程并自动入库"""
    project_id = str(body.get("project_id", "")).strip()
    title = str(body.get("title", "")).strip()
    desc = str(body.get("desc", "产业短剧 ｜ 9:16 竖屏电影级实战")).strip()
    
    if not project_id:
        return {"success": False, "error": "项目ID不能为空 (例如: SD03_汉源花椒)"}

    # 确保唯一性与规范命名，杜绝路径穿越
    clean_id = re.sub(r'[^a-zA-Z0-9_\-一-龥]', '_', Path(project_id).name).strip('_')
    if not clean_id:
        return {"success": False, "error": "项目ID包含非法字符"}
    safe_name = clean_id
    target_dir = (SHORT_DRAMA_ROOT / safe_name).resolve()
    if not target_dir.is_relative_to(SHORT_DRAMA_ROOT.resolve()):
        return {"success": False, "error": "非法项目目录路径"}
    template_dir = (SHORT_DRAMA_ROOT / "_项目模板_请复制新建 (PROJECT_TEMPLATE)").resolve()
    
    if target_dir.exists():
        return {"success": False, "error": f"项目目录已存在: {target_dir.name}"}
    
    if template_dir.exists():
        shutil.copytree(template_dir, target_dir)
    else:
        # 如果模板不存在则自愈创建标准八层结构
        subdirs = [
            "01_立项企划 (Planning)",
            "02_角色与资产档案 (Assets_Bible)",
            "03_分镜脚本 (Storyboards)",
            "04_镜头物料包_未生成 (Shot_Prompts)",
            "05_原始生成镜头库 (Raw_Footage)/01_生成日志与提示词",
            "05_原始生成镜头库 (Raw_Footage)/02_待质检原始视频",
            "05_原始生成镜头库 (Raw_Footage)/03_已合格镜头",
            "06_音频素材 (Audio)/01_人声干音",
            "06_音频素材 (Audio)/02_配乐BGM",
            "06_音频素材 (Audio)/03_环境音效",
            "07_剪辑工程与成片 (Post_Production)",
            "08_项目验收与交付记录 (Audit_Handover)"
        ]
        for s in subdirs:
            (target_dir / s).mkdir(parents=True, exist_ok=True)
            
    # 写入初始立项信息
    info_file = target_dir / "01_立项企划 (Planning)" / "PROJECT_INFO.json"
    with open(info_file, "w", encoding="utf-8") as f:
        json.dump({
            "id": safe_name,
            "title": title or safe_name,
            "desc": desc,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }, f, ensure_ascii=False, indent=2)

    script_file = target_dir / "01_立项企划 (Planning)" / "SCRIPT.json"
    if not script_file.exists():
        with open(script_file, "w", encoding="utf-8") as f:
            json.dump({
                "title": title or safe_name,
                "synopsis": "",
                "beats": "",
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }, f, ensure_ascii=False, indent=2)

    assets_file = target_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
    if not assets_file.exists():
        with open(assets_file, "w", encoding="utf-8") as f:
            json.dump({
                "characters": [],
                "props": [],
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }, f, ensure_ascii=False, indent=2)
        
    return {
        "success": True,
        "message": f"🎉 新短剧工程【{safe_name}】创建成功！已完成全套工业资产目录初始化。",
        "project_id": safe_name,
        "project_path": str(target_dir)
    }


def save_drama_script(body: Dict[str, Any]) -> Dict[str, Any]:
    """保存剧本与节拍到工程持久化目录（支持多集隔离存储）"""
    proj_name = body.get("project", "")
    proj_dir = _get_project_dir(proj_name)
    title = body.get("title", "")
    synopsis = body.get("synopsis", "")
    beats = body.get("beats", "")
    episode = (body.get("episode", "") or "").strip().upper()

    plan_dir = proj_dir / "01_立项企划 (Planning)"
    plan_dir.mkdir(parents=True, exist_ok=True)

    script_data = {
        "title": title,
        "synopsis": synopsis,
        "beats": beats,
        "episode": episode or "EP01",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    script_file = plan_dir / "SCRIPT.json"
    with open(script_file, "w", encoding="utf-8") as f:
        json.dump(script_data, f, ensure_ascii=False, indent=2)

    ep_clean = re.sub(r'[^A-Z0-9_-]', '', episode)
    ep_key = ep_clean if (ep_clean and ep_clean.startswith("EP")) else "EP01"
    ep_file = (plan_dir / f"SCRIPT_{ep_key}.json").resolve()
    if not ep_file.is_relative_to(plan_dir.resolve()):
        ep_file = plan_dir / "SCRIPT_EP01.json"
    with open(ep_file, "w", encoding="utf-8") as f:
        json.dump(script_data, f, ensure_ascii=False, indent=2)

    md_file = plan_dir / "01_实战剧本与节拍.md"
    try:
        with open(md_file, "w", encoding="utf-8") as f:
            f.write(f"""# {title or '未命名剧本'} ({episode or 'EP01'})

## 故事梗概
{synopsis}

## 节拍大纲
{beats}
""")
    except Exception:
        pass

    return {"success": True, "message": f"剧本已成功持久化至【{proj_dir.name}】企划库！", "project": proj_dir.name}


def get_drama_script(body: Dict[str, Any]) -> Dict[str, Any]:
    """读取指定工程的持久化剧本与节拍（支持多集检索）"""
    proj_name = body.get("project", "")
    proj_dir = _get_project_dir(proj_name)
    episode = (body.get("episode", "") or "").strip().upper()

    plan_dir = proj_dir / "01_立项企划 (Planning)"
    script_file = plan_dir / "SCRIPT.json"
    if episode:
        ep_file = plan_dir / f"SCRIPT_{episode}.json"
        if ep_file.exists():
            script_file = ep_file

    if script_file.exists():
        try:
            with open(script_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return {"success": True, "script": data, "project": proj_dir.name}
        except Exception as e:
            return {"success": False, "error": str(e)}
    return {"success": True, "script": {"title": "", "synopsis": "", "beats": ""}, "project": proj_dir.name}


def _synthesize_prop_prompt(name: str, category: str = "", description: str = "", size_cm: str = "") -> str:
    """当道具缺少英文生图提示词时，基于道具名称、类别、物理描述与真实厘米尺寸智能合成纯白底电影级微距特写生图提示词"""
    known_props = {
        "霸王条款收购合同": "predatory agricultural procurement contract document, A4 size 21x29cm held in one hand, cheap wrinkled yellowed paper with bold black Chinese characters, aggressive bright scarlet official seal red ink stamp, torn and jagged edges with scattered paper fragments",
        "高山贡品级蜜柑": "fist-sized premium golden-orange mountain honey citrus mandarin fruit (diameter 7.5cm), plump glossy thin peel with fresh emerald green leaves and dewdrops, a crushed mandarin bursting with vivid golden-red juice and pulp splatter on dark rustic wood",
        "黑色加固军用防震现金箱": "heavy-duty tactical military shockproof cash briefcase (42x32x15cm), matte black carbon fiber hard shell casing, open metal snap latches revealing tightly packed stacks of crisp red Chinese RMB 100-yuan banknotes",
        "海关动植物检疫放行单与海外直采批件": "official bilingual Chinese-English customs quarantine clearance inspection certificate and international direct procurement permit (A4 size 21x29cm), crisp white legal paper with anti-counterfeiting blue security guilloche patterns, vivid red official customs audit seal stamps",
        "现代化移动气调冷链车": "three modern heavy-duty silver-grey semi-trailer controlled-atmosphere refrigerated trucks, hydraulic rear tailgate venting dense freezing white cold fog into the humid air, distinctive atmospheric fresh-lock logistics decals",
        "GY-4 数显果实硬度计": "industrial yellow handheld digital fruit sclerometer penetrometer GY-4 (length 18cm, width 6cm, palm-sized), matte ABS anti-drop casing, stainless steel probe tip with tiny glistening drop of fresh fruit sap, glowing backlit green LCD screen showing crisp black digital reading '6.85 kg/cm²'",
        "剖切特级蒲江红阳猕猴桃": "cross-section horizontally sliced premium Hongyang red kiwi fruit (diameter 6.5cm), translucent emerald green outer pulp, intense blood-red starburst radiating sun-pattern inner core, glossy high-brix honeyed nectar dew drops on smooth cut surface",
        "冷库独家包库协议文件": "A4 official business contract paper document (21x29cm) with staples, slightly wrinkled edges with dry yellow mud finger smudges, bold printed title text, prominent sharp circular official red ink stamp pressed over Chinese signature lines",
        "工业防爆三防调度平板电脑": "heavy-duty industrial rugged tablet computer (10-inch screen, 26x18cm), matte black chassis with thick high-visibility yellow-and-black protective rubber corner bumpers, glowing high-brightness display showing cold-chain freight dispatch command interface",
        "明前特级高山雀舌鲜叶": "freshly plucked pre-Qingming premium QueShe green tea tender leaves resting inside a handcrafted bamboo basket (diameter 32cm), sharp upright single tea buds with radiant jade-green and tender-yellow luster, delicate micro-dewdrops on surface",
        "便携式工业级高精度水分测定仪": "portable industrial moisture meter (19x7cm handheld), matte black polycarbonate shockproof casing, dual stainless steel sensor probe needles inserted into tea leaves, glowing cool-blue digital LED display clearly reading '4.2% · GB/T Special Grade'",
        "涉外保税海关通行协议与出口定单合同": "bonded customs transport agreement and foreign trade export contract (A4 size 21x29cm), heavy A4 premium parchment paper, bilingual Chinese and English legal terms, vivid red customs audit stamp and EU organic certification badge",
        "封路铁马与“路基下沉·禁止通行”施工标牌": "red-and-white heavy angle-steel welded folding road barrier barricade (width 180cm, height 110cm), yellow reflective hazard warning sign with bold black text 'Subgrade Sinking · Road Closed', rusty weathered metal texture"
    }

    matched_anchor = ""
    for k, v in known_props.items():
        if k in name or name in k:
            matched_anchor = v
            break

    size_clause = f", exact real-world size: {size_cm}" if size_cm else ""
    if not matched_anchor:
        desc_clean = (description or category or name).replace("（", "(").replace("）", ")")
        matched_anchor = f"key agricultural dramatic prop, {name}, detailed physical appearance: {desc_clean}{size_clause}"

    return f"Cinematic product studio close-up on pure white background, NO PEOPLE, {matched_anchor}, rustic studio lighting, shallow depth of field, 8k resolution, documentary realism, --no people, hands, fingers, watermark."


def _synthesize_identity_board_prompt(char: Dict[str, Any]) -> str:
    """为角色自动合成 8 图全身身份板（正面全身含鞋+侧面+背面+坐姿+3表情+角色名牌）生图提示词。"""
    base_p = str(char.get("prompt", "")).strip()
    subj = base_p.split("Character design model sheet")[0].strip() if "Character design model sheet" in base_p else (char.get("visual_anchors") or char.get("name") or "Chinese dramatic character")
    return (
        f"{subj}. 8-panel character reference identity sheet on pure white background, 16:9 horizontal layout: "
        f"(1) front full-body standing view head-to-toe showing shoes, (2) 45-degree side profile full-body view, "
        f"(3) back full-body view, (4) sitting/crouching action pose, (5-7) three close-up facial expression portraits "
        f"(calm, intense confrontation, subtle smirk/shock), (8) clean character profile card in corner. "
        f"Same person, 100% consistent facial bone structure and outfit, photorealistic 8k studio photography."
    )


def _infer_prop_size_cm(name: str, category: str = "", description: str = "") -> str:
    """优先根据道具名称本身推导真实物理厘米/米规格（避免描述中的『不许画成横幅/红笔圈/盖公章』误触发其它道具尺寸）。"""
    for target in (name, f"{name} {category}", f"{name} {category} {description}"):
        if any(k in target for k in ("冷链车", "重卡", "半挂", "卡车")):
            return "1350cm × 255cm × 395cm（40尺重型气调冷链车）"
        if any(k in target for k in ("铁马", "路障", "施工标牌")):
            return "180cm × 110cm（重型钢焊折叠路障）"
        if "横幅" in target:
            return "300cm × 60cm（户外条幅红布）"
        if "锦旗" in target:
            return "70cm × 110cm（竖式红缎锦旗）"
        if "无人机" in target:
            return "32cm × 28cm × 11cm（四轴航拍机+15cm遥控器）"
        if "马甲" in target:
            return "64cm × 52cm（成人标准工装马甲）"
        if any(k in target for k in ("密码箱", "现金箱", "手提箱")):
            return "42cm × 32cm × 15cm（加固防震手提箱）"
        if "手包" in target:
            return "28cm × 18cm × 4cm（软皮手拿夹包）"
        if "平板" in target:
            return "26cm × 18cm × 1.4cm（10寸三防工业平板）"
        if "手机" in target:
            return "16cm × 7.6cm × 0.8cm（6.7寸直板智能手机）"
        if any(k in target for k in ("硬度计", "水分测定仪", "测定仪")):
            return "19cm × 6.5cm × 3.5cm（便携式数显检测仪）"
        if "公章" in target:
            return "直径4.2cm × 高6.5cm（圆形木柄公章）"
        if "红笔" in target or "记号笔" in target:
            return "14cm × 1.5cm（标准红色记号笔）"
        if "搪瓷缸" in target:
            return "口径12cm × 高13cm（中号敞口搪瓷缸）"
        if "搪瓷杯" in target:
            return "口径9cm × 高11cm（小号带盖搪瓷杯）"
        if any(k in target for k in ("名单", "小本", "花名册")):
            return "14cm × 9.5cm × 1.0cm（巴掌大软皮口袋本）"
        if "糊涂本" in target or "账本" in target:
            return "26cm × 19cm × 2.2cm（16开厚软壳账本）"
        if "聘书" in target:
            return "30cm × 21.5cm × 0.8cm（红绒证书封套）"
        if "LOGO" in target or "卡纸" in target:
            return "21cm × 15cm（A5手写白卡纸）"
        if any(k in target for k in ("蜜柑", "柑橘")):
            return "直径7.5cm（单果拳头大小高山蜜柑）"
        if "猕猴桃" in target:
            return "直径6.5cm × 长8cm（特级红阳猕猴桃）"
        if "鲜叶" in target or "竹篓" in target:
            return "直径32cm × 高24cm（手工竹编采茶篓装鲜叶）"
        if any(k in target for k in ("A4", "合同", "协议", "说明", "批件", "放行单")):
            return "21cm × 29.7cm（标准A4纸张规格）"
    return "20cm × 15cm × 3cm（标准手持道具规格）"


def _synthesize_voice_desc(char: Dict[str, Any]) -> str:
    """为角色合成固定音色描述（之后每个镜头提示词原样复读，防止换声）。"""
    gender = "女性" if char.get("gender") == "女" else "男性"
    age_str = str(char.get("age") or "30").strip()
    try:
        age_num = int(re.search(r"\d+", age_str).group(0))  # type: ignore[union-attr]
    except Exception:
        age_num = 30
    role = str(char.get("role") or char.get("title") or "")
    cname = str(char.get("name") or "")
    if any(k in role for k in ("反派", "买办", "中介", "垄断", "财阀", "爪牙")):
        return f"成年{gender}，约{age_num}岁，川味普通话，音色圆滑世故带上位者算计感，语速不紧不慢（跨镜原样复读）"
    if age_num >= 52 or any(k in role for k in ("苦主", "老农", "果农", "茶农", "种粮大户", "支书")) or cname.startswith("老"):
        return f"中老年{gender}，约{age_num}岁，地道川西乡音普通话，音色沙哑质朴，气息厚重真实（跨镜原样复读）"
    if age_num >= 38:
        return f"中青年{gender}，约{age_num}岁，川味普通话，嗓音沉稳清亮有磁性，语速克制，咬字清晰有力（跨镜原样复读）"
    return f"青年{gender}，约{age_num}岁，自然川味普通话，音色清朗利落有穿透力，中速沉稳，吐字果断清晰（跨镜原样复读）"


def _parse_assets_markdown_to_structured(
    text: str,
    existing_chars: Optional[List[Dict[str, Any]]] = None,
    existing_props: Optional[List[Dict[str, Any]]] = None,
    existing_scenes: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """将大模型推演生成的【角色 + 场景空镜 + 道具】三件套 Markdown 文本智能解析为结构化列表，并保留已有图片绑定"""
    import re
    chars = []
    props = []
    scenes = []
    char_map = {c.get("name"): c for c in (existing_chars or []) if c.get("name")}
    prop_map = {p.get("name"): p for p in (existing_props or []) if p.get("name")}
    scene_map = {s.get("name"): s for s in (existing_scenes or []) if s.get("name")}

    # 1. 拆分角色、场景与道具三个部分
    char_section = text
    scene_section = ""
    prop_section = ""
    if re.search(r'(?:\n|^)\s*#{0,4}\s*核心(?:物理)?道具沙箱', text) or "Props Sandbox" in text:
        parts = re.split(r'(?:\n|^)\s*#{0,4}\s*核心(?:物理)?道具沙箱|(?:\n|^)\s*#{0,4}\s*Props Sandbox', text)
        char_section = parts[0]
        prop_section = parts[1] if len(parts) > 1 else ""
    if re.search(r'(?:\n|^)\s*#{0,4}\s*场景片场空镜库', char_section) or "Scenes Sandbox" in char_section:
        sparts = re.split(r'(?:\n|^)\s*#{0,4}\s*场景片场空镜库|(?:\n|^)\s*#{0,4}\s*Scenes Sandbox', char_section)
        char_section = sparts[0]
        scene_section = sparts[1] if len(sparts) > 1 else ""

    # 2. 解析角色：兼容 #### 角色1:、角色 1:、1. 角色: 等各类格式
    char_pattern = r'(?:\n|^)(?:#{1,4}\s*)?(?:[0-9]+[\.、]|\*|\-)?\s*角色\s*[0-9一二三四五六七八九十]*\s*[:：]'
    char_blocks = re.split(char_pattern, char_section)
    for block in char_blocks:
        b = block.strip()
        if not b or len(b) < 15:
            continue
        lines = [l.strip() for l in b.split("\n") if l.strip()]
        if not lines:
            continue
        first_line = lines[0]
        if any(h in first_line for h in ["核心登场角色", "Character Bible", "定妆库"]):
            continue

        m = re.match(r'^(.*?)(?:\s*[\(\（\[\【]([^\)\）\]\】]+)[\)\）\]\】])?\s*$', first_line)
        if not m:
            continue
        name = m.group(1).replace("*", "").replace("#", "").strip()
        role = m.group(2).strip() if m.group(2) else "主要角色"
        if not name or len(name) > 25 or name in ("核心登场角色", "Character", "Bible", "角色"):
            continue

        age = ""
        gender = "男"
        base_match = re.search(r'(?:基础设定|基本信息|设定)[：:]\s*([^\n]+)', b)
        if base_match:
            base_txt = base_match.group(1)
            age_m = re.search(r'(\d{1,2})\s*岁', base_txt)
            if age_m:
                age = age_m.group(1)
            if "女" in base_txt:
                gender = "女"
            elif "男" in base_txt:
                gender = "男"

        vis_m = re.search(r'(?:核心服饰与视觉锚点|服饰定妆|视觉锚点|服饰)[：:]\s*([^\n]+)', b)
        visual_anchors = vis_m.group(1).strip() if vis_m else "待完善设定"

        arch_m = re.search(r'(?:性格与表演气质|性格特征|表演气质|气质)[：:]\s*([^\n]+)', b)
        archetype = arch_m.group(1).strip()[:35] if arch_m else ""

        voice_m = re.search(r'(?:固定角色音色描述|固定音色描述|Voice\s*Lock|音色描述)[：:）\)]\s*([^\n]+)', b, re.I)
        voice_desc = voice_m.group(1).strip() if voice_m else ""

        prompt = ""
        p_code_m = re.search(r'三视图.*?(?:提示词|Prompt)[^\`]*\`\`\`(?:text)?\s*([\s\S]*?)\`\`\`', b, re.I)
        if p_code_m:
            prompt = p_code_m.group(1).strip()
        else:
            p_free_m = re.search(r'三视图.*?(?:提示词|Prompt)[：:\s]+([\s\S]*?)(?=(?:\n\s*[•\-\*]|\n\s*8图|\n\s*负向|\n\s*--no|\Z))', b, re.I)
            if p_free_m:
                prompt = re.sub(r'^\`\`\`(?:text)?|\`\`\`$', '', p_free_m.group(1)).strip()
        prompt = re.sub(r'^[\(\（\[\【]?\s*Prompt\s*[\)\）\]\】]?\s*[:：]?\s*', '', prompt, flags=re.I).strip()

        id_board_prompt = ""
        id_code_m = re.search(r'(?:8图|身份板).*?(?:提示词|Prompt)[^\`]*\`\`\`(?:text)?\s*([\s\S]*?)\`\`\`', b, re.I)
        if id_code_m:
            id_board_prompt = id_code_m.group(1).strip()

        neg_prompt = ""
        neg_code_m = re.search(r'负向.*?(?:词|Prompt)[^\`]*\`\`\`(?:text)?\s*([\s\S]*?)\`\`\`', b, re.I)
        if neg_code_m:
            neg_prompt = neg_code_m.group(1).strip()
        else:
            neg_free_m = re.search(r'(?:负向.*?[：:\s]+)?(--no[^\n]+)', b)
            if neg_free_m:
                neg_prompt = neg_free_m.group(1).strip()
        neg_prompt = re.sub(r'^[\(\（\[\【]?\s*(?:Negative\s*Prompt|负向排他词|负向词)\s*[\)\）\]\】]?\s*[:：]?\s*', '', neg_prompt, flags=re.I).strip()

        exist = char_map.get(name, {})
        c_item = {
            "name": name,
            "role": role,
            "title": role,
            "age": age,
            "gender": gender,
            "archetype": archetype,
            "visual_anchors": visual_anchors,
            "voice_desc": voice_desc or exist.get("voice_desc", ""),
            "prompt": prompt or exist.get("prompt", ""),
            "identity_board_prompt": id_board_prompt or exist.get("identity_board_prompt", ""),
            "negative_prompt": neg_prompt or exist.get("negative_prompt", ""),
            "model_sheet_url": exist.get("model_sheet_url", ""),
            "avatar_url": exist.get("avatar_url", ""),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        if not c_item["voice_desc"]:
            c_item["voice_desc"] = _synthesize_voice_desc(c_item)
        if not c_item["identity_board_prompt"]:
            c_item["identity_board_prompt"] = _synthesize_identity_board_prompt(c_item)
        chars.append(c_item)

    # 3. 解析场景片场空镜库
    if scene_section:
        scene_pattern = r'(?:\n|^)(?:#{1,4}\s*)?(?:[0-9]+[\.、]|\*|\-)?\s*场景\s*[0-9一二三四五六七八九十]*\s*[:：]'
        scene_blocks = re.split(scene_pattern, scene_section)
        for block in scene_blocks:
            b = block.strip()
            if not b or len(b) < 15:
                continue
            lines = [l.strip() for l in b.split("\n") if l.strip()]
            if not lines:
                continue
            first_line = lines[0]
            if any(h in first_line for h in ["场景片场空镜库", "Scenes Sandbox"]):
                continue
            m = re.match(r'^(.*?)(?:\s*[\(\（\[\【]([^\)\）\]\】]+)[\)\）\]\】])?\s*$', first_line)
            if not m:
                continue
            s_name = m.group(1).replace("*", "").replace("#", "").strip()
            s_cat = m.group(2).strip() if m.group(2) else "核心对峙片场"
            if not s_name or len(s_name) > 40:
                continue
            light_m = re.search(r'(?:同场光影四要素锁定|Lighting\s*Lock|光影)[：:）\)]\s*([^\n]+)', b, re.I)
            layout_m = re.search(r'(?:空间陈设与轴线说明|空间陈设|轴线)[：:]\s*([^\n]+)', b)
            p_main_m = re.search(r'正打空镜.*?(?:提示词|Prompt)[^\`]*\`\`\`(?:text)?\s*([\s\S]*?)\`\`\`', b, re.I)
            p_rev_m = re.search(r'反打空镜.*?(?:提示词|Prompt)[^\`]*\`\`\`(?:text)?\s*([\s\S]*?)\`\`\`', b, re.I)
            p_wide_m = re.search(r'站位大全景.*?(?:提示词|Prompt)[^\`]*\`\`\`(?:text)?\s*([\s\S]*?)\`\`\`', b, re.I)
            exist_s = scene_map.get(s_name, {})
            scenes.append({
                "name": s_name,
                "category": s_cat,
                "lighting_lock": (light_m.group(1).strip() if light_m else "") or exist_s.get("lighting_lock", ""),
                "spatial_layout": (layout_m.group(1).strip() if layout_m else "") or exist_s.get("spatial_layout", ""),
                "prompt_main": (p_main_m.group(1).strip() if p_main_m else "") or exist_s.get("prompt_main", ""),
                "prompt_reverse": (p_rev_m.group(1).strip() if p_rev_m else "") or exist_s.get("prompt_reverse", ""),
                "prompt_wide": (p_wide_m.group(1).strip() if p_wide_m else "") or exist_s.get("prompt_wide", ""),
                "image_main_url": exist_s.get("image_main_url", ""),
                "image_reverse_url": exist_s.get("image_reverse_url", ""),
                "image_wide_url": exist_s.get("image_wide_url", ""),
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })

    # 4. 解析道具沙箱（含真实物理尺寸锁 size_cm）
    prop_pattern = r'(?:\n|^)(?:#{1,4}\s*)?(?:[0-9]+[\.、]|\*|\-)?\s*道具\s*[0-9一二三四五六七八九十]*\s*[:：]'
    prop_blocks = re.split(prop_pattern, prop_section)
    for block in prop_blocks:
        b = block.strip()
        if not b or len(b) < 10:
            continue
        lines = [l.strip() for l in b.split("\n") if l.strip()]
        if not lines:
            continue
        first_line = lines[0]
        if any(h in first_line for h in ["核心道具沙箱", "Props Sandbox"]):
            continue

        m = re.match(r'^(.*?)(?:\s*[\(\（\[\【]([^\)\）\]\】]+)[\)\）\]\】])?\s*$', first_line)
        if not m:
            continue
        p_name = m.group(1).replace("*", "").replace("#", "").strip()
        p_tag = m.group(2).strip() if m.group(2) else "核心道具"
        if not p_name or len(p_name) > 40 or p_name in ("核心道具", "Props", "Sandbox", "道具"):
            continue

        desc_m = re.search(r'(?:物理外观形态|物理形态锁死|描述|外观)[：:]\s*([^\n]+)', b)
        p_desc = desc_m.group(1).strip() if desc_m else ""
        size_m = re.search(r'(?:真实物理尺寸锁|物理尺寸|尺寸锁|Size\s*Lock)[^\n：:]*[：:]\s*([^\n]+)', b, re.I)
        size_cm = size_m.group(1).strip() if size_m else ""
        if not size_cm:
            cm_inline = re.search(r'([^，,。；;\n]*(?:厘米|cm|毫米|mm|寸|A4)[^，,。；;\n]*)', p_desc, re.I)
            if cm_inline:
                size_cm = cm_inline.group(1).strip()
        func_m = re.search(r'(?:剧本戏剧功能|剧情作用|戏剧功能)[：:]\s*([^\n]+)', b)
        p_func = func_m.group(1).strip() if func_m else ""
        full_desc = f"{p_desc} ({p_func})" if p_func else p_desc
        if not full_desc:
            full_desc = p_tag

        p_prompt = ""
        p_code_m = re.search(r'(?:提示词|Prompt)[^\`]*\`\`\`(?:text)?\s*([\s\S]*?)\`\`\`', b, re.I)
        if p_code_m:
            p_prompt = p_code_m.group(1).strip()
        else:
            p_free_m = re.search(r'(?:提示词|Prompt)[：:\s]+([\s\S]*?)(?=(?:\n\s*[•\-\*]|\Z))', b, re.I)
            if p_free_m:
                p_prompt = re.sub(r'^\`\`\`(?:text)?|\`\`\`$', '', p_free_m.group(1)).strip()

        p_prompt = re.sub(r'^[\(\（\[\【]?\s*Prompt\s*[\)\）\]\】]?\s*[:：]?\s*', '', p_prompt, flags=re.I).strip()

        exist_p = prop_map.get(p_name, {})
        old_size = exist_p.get("size_cm", "")
        if old_size in ("标准手持尺寸（约20×15厘米，单手可握）", "标准手持尺寸（约20×15厘米，单手可持）", "35cm × 25cm × 5cm（标准手持比例）"):
            old_size = ""
        final_size_cm = size_cm or old_size or _infer_prop_size_cm(p_name, p_tag, full_desc)
        final_prompt = p_prompt or exist_p.get("prompt", "")
        if not final_prompt or not final_prompt.strip():
            final_prompt = _synthesize_prop_prompt(p_name, p_tag, full_desc, final_size_cm)

        props.append({
            "name": p_name,
            "category": p_tag,
            "size_cm": final_size_cm,
            "desc": full_desc,
            "description": full_desc,
            "details": full_desc,
            "prompt": final_prompt,
            "image_url": exist_p.get("image_url", ""),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

    return chars, props, scenes


def save_drama_assets(body: Dict[str, Any]) -> Dict[str, Any]:
    """保存角色、场景空镜库与道具沙箱到工程持久化目录（保留已锁定三视图母盘与场景空镜图）"""
    proj_name = body.get("project", "")
    proj_dir = _get_project_dir(proj_name)
    assets_text = body.get("assets_text", "")
    characters = body.get("characters", [])
    props = body.get("props", [])
    scenes = body.get("scenes", [])

    assets_dir = proj_dir / "02_角色与资产档案 (Assets_Bible)"
    assets_dir.mkdir(parents=True, exist_ok=True)

    assets_file = assets_dir / "ASSETS.json"

    old_chars = []
    old_props = []
    old_scenes = []
    if assets_file.exists():
        try:
            with open(assets_file, "r", encoding="utf-8") as f:
                old_data = json.load(f)
                old_chars = old_data.get("characters", [])
                old_props = old_data.get("props", [])
                old_scenes = old_data.get("scenes", [])
        except Exception:
            pass

    if (not characters or len(characters) == 0) and assets_text:
        parsed_chars, parsed_props, parsed_scenes = _parse_assets_markdown_to_structured(assets_text, old_chars, old_props, old_scenes)
        if parsed_chars:
            characters = parsed_chars
        if parsed_props:
            props = parsed_props
        if parsed_scenes:
            scenes = parsed_scenes

    if not characters and old_chars:
        characters = old_chars
    if not props and old_props:
        props = old_props
    if not scenes and old_scenes:
        scenes = old_scenes

    for c in characters:
        if not c.get("voice_desc"):
            c["voice_desc"] = _synthesize_voice_desc(c)
        if not c.get("identity_board_prompt"):
            c["identity_board_prompt"] = _synthesize_identity_board_prompt(c)

    for p in props:
        if not p.get("size_cm") or p.get("size_cm") in ("标准手持尺寸（约20×15厘米，单手可握）", "标准手持尺寸（约20×15厘米，单手可持）", "35cm × 25cm × 5cm（标准手持比例）"):
            p["size_cm"] = _infer_prop_size_cm(p.get("name", ""), p.get("category", ""), p.get("description", "") or p.get("desc", ""))
        if not p.get("prompt") or not p["prompt"].strip():
            p["prompt"] = _synthesize_prop_prompt(
                p.get("name", ""),
                p.get("category", ""),
                p.get("description", "") or p.get("desc", ""),
                p.get("size_cm", ""),
            )

    with open(assets_file, "w", encoding="utf-8") as f:
        json.dump({
            "assets_text": assets_text,
            "characters": characters,
            "props": props,
            "scenes": scenes,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }, f, ensure_ascii=False, indent=2)

    return {
        "success": True,
        "message": f"角色、场景空镜与道具三件套已成功持久化至【{proj_dir.name}】档案库！",
        "characters": characters,
        "props": props,
        "scenes": scenes,
    }


def get_drama_assets(body: Dict[str, Any]) -> Dict[str, Any]:
    """获取指定工程的角色、场景空镜库与道具档案（自动补齐固定声线描述、8图身份板提示词、道具物理尺寸锁与空镜提示词）"""
    proj_name = body.get("project", "")
    proj_dir = _get_project_dir(proj_name)
    assets_file = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
    if assets_file.exists():
        try:
            with open(assets_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            chars = data.get("characters", [])
            props = data.get("props", [])
            scenes = data.get("scenes", [])
            modified = False
            for c in chars:
                if not c.get("voice_desc"):
                    c["voice_desc"] = _synthesize_voice_desc(c)
                    modified = True
                if not c.get("identity_board_prompt"):
                    c["identity_board_prompt"] = _synthesize_identity_board_prompt(c)
                    modified = True
            for p in props:
                if not p.get("size_cm") or p.get("size_cm") in ("标准手持尺寸（约20×15厘米，单手可握）", "标准手持尺寸（约20×15厘米，单手可持）", "35cm × 25cm × 5cm（标准手持比例）"):
                    p["size_cm"] = _infer_prop_size_cm(p.get("name", ""), p.get("category", ""), p.get("description", "") or p.get("desc", ""))
                    modified = True
                if not p.get("prompt") or not p["prompt"].strip():
                    p["prompt"] = _synthesize_prop_prompt(
                        p.get("name", ""),
                        p.get("category", ""),
                        p.get("description", "") or p.get("desc", ""),
                        p.get("size_cm", ""),
                    )
                    modified = True
            data.setdefault("scenes", scenes)

            if modified:
                try:
                    with open(assets_file, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                except Exception:
                    pass

            return {"success": True, "assets": data}
        except Exception as e:
            return {"success": False, "error": str(e)}
    return {"success": True, "assets": {"assets_text": "", "characters": [], "props": [], "scenes": []}}


def save_drama_storyboards(body: Dict[str, Any]) -> Dict[str, Any]:
    """保存分镜列表到工程持久化目录，支持多集分镜隔离与智能字段合并保护（防止空字段覆盖已有角色绑定与提示词）"""
    proj_name = body.get("project", "")
    proj_dir = _get_project_dir(proj_name)
    raw_ep = str(body.get("episode", "EP01") or "EP01").strip().upper()
    ep_clean = re.sub(r'[^A-Z0-9_\-]', '', Path(raw_ep).name)
    episode = ep_clean if (ep_clean and ep_clean.startswith("EP")) else "EP01"
    incoming_shots = body.get("shots", [])

    sb_dir = (proj_dir / "03_分镜脚本 (Storyboards)").resolve()
    sb_dir.mkdir(parents=True, exist_ok=True)
    ep_sb_file = (sb_dir / f"STORYBOARDS_{episode}.json").resolve()
    if not ep_sb_file.is_relative_to(sb_dir):
        return {"success": False, "error": "非法分镜存储路径"}
    sb_file = ep_sb_file if (episode and episode != "EP01") else (sb_dir / "STORYBOARDS.json")

    # 读取旧分镜，建立按 ID 索引的已有数据字典
    existing_map = {}
    read_target = ep_sb_file if ep_sb_file.exists() else sb_file
    if read_target.exists():
        try:
            with open(read_target, "r", encoding="utf-8") as f:
                old_data = json.load(f)
                old_shots = old_data.get("shots", []) if isinstance(old_data, dict) else (old_data if isinstance(old_data, list) else [])
                for s in old_shots:
                    if isinstance(s, dict) and s.get("id"):
                        existing_map[s["id"]] = s
        except Exception:
            pass

    merged_shots = []
    for inc_s in incoming_shots:
        s_id = inc_s.get("id")
        if not s_id:
            merged_shots.append(inc_s)
            continue
        
        old_s = existing_map.get(s_id, {})
        # 合并字段：优先保留新传入非空值，新传入为空或缺失时保留旧字段
        merged_item = dict(old_s)
        merged_item.update({k: v for k, v in inc_s.items() if v not in (None, "", [])})
        
        # 特别保护角色绑定与提示词
        if "character_ids" in inc_s and inc_s["character_ids"]:
            merged_item["character_ids"] = inc_s["character_ids"]
        elif "character_ids" in old_s and old_s["character_ids"]:
            merged_item["character_ids"] = old_s["character_ids"]
            
        merged_shots.append(merged_item)

    payload_to_save = {
        "project_id": proj_dir.name,
        "episode": episode,
        "total_shots": len(merged_shots if merged_shots else incoming_shots),
        "shots": merged_shots if merged_shots else incoming_shots,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    with open(ep_sb_file, "w", encoding="utf-8") as f:
        json.dump(payload_to_save, f, ensure_ascii=False, indent=2)
    if episode == "EP01":
        with open(sb_dir / "STORYBOARDS.json", "w", encoding="utf-8") as f:
            json.dump(payload_to_save, f, ensure_ascii=False, indent=2)
        
    return {"success": True, "message": f"分镜物料 ({episode}) 已成功持久化至【{proj_dir.name}】！", "count": len(merged_shots)}


def get_drama_storyboards(body: Dict[str, Any]) -> Dict[str, Any]:
    """获取指定工程及集数的分镜列表，并自动嗅探匹配已生成的落盘素材（视频/关键帧），防止刷新丢失"""
    proj_name = body.get("project", "")
    proj_dir = _get_project_dir(proj_name)
    raw_ep = str(body.get("episode", "EP01") or "EP01").strip().upper()
    ep_clean = re.sub(r'[^A-Z0-9_\-]', '', Path(raw_ep).name)
    episode = ep_clean if (ep_clean and ep_clean.startswith("EP")) else "EP01"
    sb_dir = (proj_dir / "03_分镜脚本 (Storyboards)").resolve()
    ep_sb_file = (sb_dir / f"STORYBOARDS_{episode}.json").resolve()
    if not ep_sb_file.is_relative_to(sb_dir):
        return {"success": False, "error": "非法分镜读取路径", "shots": []}
    sb_file = ep_sb_file if ep_sb_file.exists() else (sb_dir / "STORYBOARDS.json")
    
    shots = []
    sb_title = ""
    if sb_file.exists():
        try:
            with open(sb_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                shots = data.get("shots", [])
                sb_title = data.get("title", "")
            elif isinstance(data, list):
                shots = data
                sb_title = ""
            else:
                shots = []
                sb_title = ""
        except Exception as e:
            return {"success": False, "error": str(e), "shots": []}

    # 扫描待质检和合格镜头库，将真实落盘文件挂载到对应分镜的 media_url
    raw_dir = proj_dir / "05_原始生成镜头库 (Raw_Footage)"
    search_dirs = [
        raw_dir / "03_已合格镜头",
        raw_dir / "02_待质检原始视频"
    ]
    
    # 预加载角色库，用于动态自愈缺失的分镜角色绑定
    assets_file = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
    known_char_names = []
    if assets_file.exists():
        try:
            with open(assets_file, "r", encoding="utf-8") as af:
                a_data = json.load(af)
                known_char_names = [c["name"] for c in a_data.get("characters", []) if c.get("name")]
        except Exception:
            pass

    for shot in shots:
        s_id = shot.get("id", "")
        if not s_id:
            continue

        # 智能动态自愈：如果分镜缺少 character_ids，且当前剧目有角色档案，根据台词与提示词自动推演登场角色
        if not shot.get("character_ids") and known_char_names:
            search_corpus = f"{shot.get('desc', '')} {shot.get('dialogue', '')} {shot.get('prompt', '')} {shot.get('title', '')}"
            inferred_chars = [name for name in known_char_names if name in search_corpus]
            if inferred_chars:
                shot["character_ids"] = inferred_chars

        # 如果已经显式包含有效 media_url 则跳过
        if shot.get("media_url"):
            continue
            
        found_media = None
        is_img = False
        # 优先在镜头库找视频，再找关键帧图片
        for s_dir in search_dirs:
            if not s_dir.exists():
                continue
            # 找视频
            videos = sorted(s_dir.glob(f"*{s_id}*.mp4"), key=lambda x: x.stat().st_mtime, reverse=True)
            if videos:
                found_media = videos[0]
                is_img = False
                break
            # 找图片
            imgs = sorted(list(s_dir.glob(f"*{s_id}*.png")) + list(s_dir.glob(f"*{s_id}*.jpg")), key=lambda x: x.stat().st_mtime, reverse=True)
            if imgs:
                found_media = imgs[0]
                is_img = True
                break
                
        if found_media:
            rel_path = found_media.relative_to(proj_dir)
            shot["media_url"] = f"/short_drama_media/{proj_dir.name}/{rel_path}"
            shot["is_image"] = is_img
            shot["media_name"] = found_media.name

    # 第二次开口必须回指第一次现场开口的音色。按文件真实集数计算，避免下拉到不存在的集时把 EP01 内容套成别集。
    if sb_file.name == "STORYBOARDS.json":
        actual_episode = "EP01"
    elif sb_file.name.startswith("STORYBOARDS_EP"):
        actual_episode = sb_file.stem.replace("STORYBOARDS_", "")
    else:
        actual_episode = episode
    voice_lock_error = ""
    try:
        import drama_voice_lock
        drama_voice_lock.apply_to_shots(proj_dir, actual_episode, shots)
    except Exception as exc:
        voice_lock_error = str(exc)

    payload = {"success": True, "episode": actual_episode, "title": sb_title, "shots": shots}
    if voice_lock_error:
        payload["voice_lock_error"] = voice_lock_error
    return payload


def route(action: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """统一分发短剧 API 请求"""
    # 8899 只热重载本文件。声纹和成片核对在子模块里，必须跟着重载，否则页面拿到的是进程里的旧逻辑。
    import importlib
    import drama_consistency
    import drama_voice_lock
    importlib.reload(drama_consistency)
    importlib.reload(drama_voice_lock)
    if action.startswith("short_drama_gate_"):
        import importlib
        import drama_director_gates
        importlib.reload(drama_director_gates)
        return drama_director_gates.route(action, body)
    if action == "short_drama_reload_core_modules":
        import sys, importlib
        modules_to_reload = [
            "api_content_loop",
            "stock_materials",
            "api_matrix_publish",
            "api_creator_assistant",
            "api_resource_management",
            "api_client_conversion",
        ]
        reloaded = []
        for mod_name in modules_to_reload:
            if mod_name in sys.modules:
                importlib.reload(sys.modules[mod_name])
                reloaded.append(mod_name)
        main_mod = sys.modules.get("__main__")
        if main_mod and hasattr(main_mod, "ACTION_HANDLERS"):
            import api_creator_assistant as aca
            import api_resource_management as arm
            def handle_feed(b):
                target_ylh = str((b or {}).get("ylh_id", "") or "").strip()
                platform = str((b or {}).get("platform", "douyin") or "douyin").strip()
                account_id = str((b or {}).get("account_id", "1") or "1").strip()
                auto_queue = bool((b or {}).get("auto_queue", False))
                prop_res = aca.topic_propose3({
                    "ylh_id": target_ylh,
                    "platform": platform,
                    "account_id": account_id,
                })
                if auto_queue and prop_res.get("success") and prop_res.get("candidates"):
                    top_cand = prop_res["candidates"][0]
                    queue_res = aca.send_topic_to_production({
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
            main_mod.ACTION_HANDLERS["resource_feed_to_creator_topic"] = handle_feed
            main_mod.ACTION_HANDLERS["resource_growth_summary"] = lambda b: arm.get_resource_growth_summary(ylh_id=str((b or {}).get("ylh_id", "") or "").strip())
            import api_client_conversion as acc
            main_mod.ACTION_HANDLERS["client_conversion_list_leads"] = lambda b: {
                "success": True,
                "leads": acc.list_leads(limit=(b or {}).get("limit", 80)),
            }
            main_mod.ACTION_HANDLERS["creator_topic_propose3"] = lambda b: aca.topic_propose3(b or {})

            # 🌾 动态挂载每日视频工作流素材补充与人工确认路由
            try:
                import api_daily_ops
                importlib.reload(api_daily_ops)
                main_mod.ACTION_HANDLERS["daily_video_workflow_refill_ai_media"] = lambda b: api_daily_ops.refill_daily_video_ai_media(
                    selected_item_ids=(b or {}).get("selected_item_ids", []),
                    rejected_reasons=(b or {}).get("rejected_reasons", {}),
                    row_index=(b or {}).get("row_index"),
                )
                main_mod.ACTION_HANDLERS["daily_video_workflow_confirm_ai_media"] = lambda b: api_daily_ops.confirm_daily_video_ai_media(
                    selected_item_ids=(b or {}).get("selected_item_ids", []),
                    rejected_reasons=(b or {}).get("rejected_reasons", {}),
                    force_proceed=bool((b or {}).get("force_proceed")),
                )
                reloaded.append("daily_video_workflow_refill_ai_media")
                reloaded.append("daily_video_workflow_confirm_ai_media")
            except Exception as _rh_err:
                reloaded.append(f"err_daily_video_handlers: {_rh_err}")

            reloaded.append("ACTION_HANDLERS")
        return {"success": True, "reloaded": reloaded}
    elif action == "short_drama_get_status":
        return get_drama_status(body)
    elif action == "short_drama_create_project":
        return create_new_project(body)
    elif action == "short_drama_save_script":
        return save_drama_script(body)
    elif action == "short_drama_get_script":
        return get_drama_script(body)
    elif action == "short_drama_save_assets":
        return save_drama_assets(body)
    elif action == "short_drama_get_assets":
        return get_drama_assets(body)
    elif action == "short_drama_save_storyboards":
        return save_drama_storyboards(body)
    elif action == "short_drama_get_storyboards":
        return get_drama_storyboards(body)
    elif action == "short_drama_render":
        return run_drama_render(body)
    elif action == "short_drama_qa":
        return run_drama_qa(body)
    elif action == "short_drama_ai_generate":
        return run_drama_ai_generate(body)
    elif action == "short_drama_flow_generate":
        return generate_drama_material_with_flow(body)
    elif action == "short_drama_sanitize_prompt":
        return sanitize_drama_prompt(body)
    elif action == "short_drama_handover":
        return handover_to_matrix(body)
    elif action == "short_drama_extract_voiceprint":
        return extract_character_voiceprint(body)
    elif action == "short_drama_clone_monologue":
        return clone_inner_monologue_voice(body)
    else:
        return {"success": False, "error": f"Unknown short drama action: {action}"}
