# -*- coding: utf-8 -*-
"""产业资源素材自动分批：上传后把对外素材分进四个制作批次，路径A按批次取素材。

目录（都在资源档案的 01_公开多媒体素材 下）：
- videos/ images/            原片，唯一正本，这里不改、不删
- 02_高质精炼切片库/          切片，文件名 SLICE_<来源>__<起点>s_<画面>.mp4
- 01_分批制作素材库/Batch_0N_<主题>/   放的是硬链接，不占额外空间
- 01_分批制作素材库/batches.json      批次清单，页面和路径A都以它为准

规则：
- 四个批次主题第一次建档时定下，之后不改。AI 按档案写；失败用四个固定角度。
- 每个素材只进一个批次。按视觉打标挑最贴的批次，满了或明显比别的批多就放次贴的。
- 一段原片切过之后，批次里只用它的切片，原片退出批次，免得原片和切片画面重叠。
- 某批不到 MIN_PER_BATCH 个素材时，从长视频里切出不重叠的片段补齐；切完还不够就标“素材不足”。
- 只处理对外素材，敏感件在保密目录，这里不会扫到。不借用其他档案的素材。
"""
from __future__ import annotations

import contextlib
import fcntl
import glob
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import storage_paths

logger = logging.getLogger("resource_batches")

PUBLIC_DIR = "01_公开多媒体素材"
BATCH_ROOT_DIR = "01_分批制作素材库"
SLICE_DIR = "02_高质精炼切片库"
MANIFEST_NAME = "batches.json"
RETIRED_DIR = "_已移出"
SOURCE_DIRS = ("videos", "images")

BATCH_COUNT = 4
MAX_BATCH_COUNT = 16
MIN_PER_BATCH = 8      # 4 条视频每条至少 2 个不同素材
MAX_PER_BATCH = 16     # 4 条 × 4 个镜头
USABLE_PER_BATCH = 4   # 少于这个数，路径A做不出 4 条不重复的视频
BALANCE_SLACK = 2      # 某批比最少的批多出这么多就先放别的批
SLICE_SECONDS = 4.5
SLICE_GUARD_SECONDS = 0.1  # 切片时长预留 0.1s 保护间隔，防 ffmpeg 帧对齐越过下一段起点
MIN_SLICE_SOURCE = 8.0  # 短于这个时长的视频不切
MAX_SLICES_PER_VIDEO = 16

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
SLICE_RE = re.compile(r"^SLICE_(?P<parent>.+?)__(?P<start>\d+(?:\.\d+)?)s_")
RAW_RE = re.compile(r"^(?P<parent>.+?_现场视频_\d+)")
YLH_RE = re.compile(r"YLH[A-Z]{2}\d{10}")

FFMPEG_BIN = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE_BIN = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"

# AI 写不出主题时用的四个角度，和路径A原有的四个主题一致。
FALLBACK_THEMES = [
    {"name": "现状实勘", "brief": "讲这块地眼下什么样，到现场能看到什么。",
     "cuts": ["地上现状和交付状态", "位置和规模", "现场看得到的水源、道路", "什么样的人值得来看一趟"]},
    {"name": "成本算账", "brief": "讲接手要花哪些钱。只能引用档案里的数字，不许自己算总账，不许写收益、回本周期和补贴。",
     "cuts": ["租金是多少", "付款方式对现金流的影响", "转让费或地上物对价", "进场前还要预留哪些开支（只列项目，不写金额）"]},
    {"name": "风险排雷", "brief": "讲接手前要核实什么。条件不足就照实说，档案没写的说“到现场确认”，不许说“没问题”“零风险”。",
     "cuts": ["水源够不够用", "用电和道路的实际情况", "用途限制和能不能干", "合同与权属要核对哪些"]},
    {"name": "产业规划", "brief": "讲这块地适合谁来干什么。只能按地块条件和用途限制讲，不许违背用途限制，不许写收益和补贴。",
     "cuts": ["现有条件适合的经营方向", "适合什么样的经营者", "地块条件和经营方向怎么匹配", "接手后第一步该做什么"]},
]

_SYNC_LOCKS: Dict[str, threading.Lock] = {}
_SYNC_LOCKS_GUARD = threading.Lock()
_PENDING_TIMERS: Dict[str, threading.Timer] = {}
SYNC_DEBOUNCE_SECONDS = 20.0


class BatchError(RuntimeError):
    pass


# ---------------------------------------------------------------- 路径与清单
def sanitize_ylh(ylh_id: Any) -> str:
    m = YLH_RE.search(str(ylh_id or "").upper())
    if not m:
        raise BatchError(f"资源编号不合法：{ylh_id}")
    return m.group(0)


def asset_dir_for(ylh_id: str) -> Optional[Path]:
    root = storage_paths.RESOURCE_ASSET_ROOT
    if not root.exists():
        return None
    for p in sorted(root.glob(f"**/{glob.escape(ylh_id)}*")):
        if p.is_dir() and p.resolve().is_relative_to(root.resolve()):
            return p
    return None


def _paths(ylh_id: str) -> Dict[str, Path]:
    asset = asset_dir_for(ylh_id)
    if not asset:
        raise BatchError(f"未找到资源目录: {ylh_id}")
    media = asset / PUBLIC_DIR
    batch_root = media / BATCH_ROOT_DIR
    return {"asset": asset, "media": media, "batch_root": batch_root,
            "slices": media / SLICE_DIR, "manifest": batch_root / MANIFEST_NAME}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def load_manifest(ylh_id: str) -> Optional[Dict[str, Any]]:
    try:
        path = _paths(ylh_id)["manifest"]
    except BatchError:
        return None
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(f"批次清单读取失败 {path}: {exc}")
        return None


def _write_manifest(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".batches_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


class _FileLock:
    """跨进程锁，Studio 和补建脚本同时跑也不会写坏清单。"""

    def __init__(self, path: Path):
        self.path = path.with_name(".batches.lock")

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


# ---------------------------------------------------------------- 素材
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_duration(path: Path) -> float:
    try:
        out = subprocess.run(
            [FFPROBE_BIN, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        return float(out.stdout.strip() or 0.0)
    except Exception:
        return 0.0


def slice_parent(name: str) -> str:
    """切片或原片对应的来源名，和防重台账的算法一致。"""
    m = SLICE_RE.match(name)
    if m:
        return m.group("parent")
    m = RAW_RE.match(name)
    if m:
        return m.group("parent")
    return Path(name).stem


def _kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in VIDEO_EXTS:
        return "slice" if path.name.startswith("SLICE_") else "video"
    return "image"


def _media_ok(path: Path) -> bool:
    return (path.is_file() and path.suffix.lower() in (VIDEO_EXTS | IMAGE_EXTS)
            and not path.name.startswith(("UNUSED_", ".")) and ".bak" not in path.name)


def scan_sources(media_dir: Path) -> List[Dict[str, Any]]:
    """原片目录和切片库里的对外素材（只看一层，不进 .frames 之类的缓存目录），同内容只留一份。"""
    out: List[Dict[str, Any]] = []
    seen: Dict[str, str] = {}
    for sub in SOURCE_DIRS + (SLICE_DIR,):
        folder = media_dir / sub
        if not folder.is_dir():
            continue
        for f in sorted(folder.iterdir()):
            if not _media_ok(f):
                continue
            digest = sha256_file(f)
            if digest in seen:
                continue
            seen[digest] = str(f)
            out.append({"source": str(f.relative_to(media_dir)), "name": f.name, "sha256": digest, "kind": _kind(f)})
    return out


# ---------------------------------------------------------------- 主题
def _profile_text(ylh_id: str) -> str:
    try:
        import land_facts
        land = land_facts.get_land_facts(ylh_id) or {}
    except Exception:
        land = {}
    try:
        import api_resource_management
        profile = api_resource_management.find_profile_by_ylh_id(ylh_id) or {}
    except Exception:
        profile = {}
    if not profile and not land:
        return ""
    unknown = "档案未写"
    keys = [("所在区域", "location"), ("面积", "area"), ("租金/对价", "rent"), ("转让费", "transfer_fee"),
            ("付款方式", "payment"), ("水源", "water"), ("电力", "power"), ("道路", "road"),
            ("地上现状", "crop_now"), ("用途限制", "restriction")]
    lines = [f"【标题】{profile.get('title', '')}", f"【类型】{profile.get('category_label', '')}"]
    lines += [f"【{label}】{land.get(key) or unknown}" for label, key in keys]
    lines.append(f"【业主补充】{str(profile.get('detail_text') or '')[:600]}")
    return "\n".join(lines)


def _extract_json(text: str) -> Any:
    text = str(text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    for candidate in (text, text[text.find("{"): text.rfind("}") + 1] if "{" in text else ""):
        if not candidate:
            continue
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    return None


def _clean_theme(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    name = re.sub(r"[\\/:*?\"<>|\s]+", "", str(raw.get("name") or ""))[:12]
    brief = str(raw.get("brief") or "").strip()[:120]
    cuts = [str(c).strip()[:30] for c in (raw.get("cuts") or []) if str(c).strip()][:4]
    elements = [str(e).strip()[:30] for e in (raw.get("elements") or []) if str(e).strip()][:6]
    if not name or not brief:
        return None
    return {"name": name, "brief": brief, "cuts": cuts, "elements": elements}


_FALLBACK_SUFFIXES = ("全景", "细节", "条件", "实拍")


def _fallback_themes(batch_count: int) -> List[Dict[str, Any]]:
    out = [dict(t, elements=[]) for t in FALLBACK_THEMES]
    if batch_count <= len(out):
        return out[:batch_count]
    idx = 0
    while len(out) < batch_count:
        base = FALLBACK_THEMES[idx % len(FALLBACK_THEMES)]
        round_no = idx // len(FALLBACK_THEMES)
        suffix = _FALLBACK_SUFFIXES[round_no % len(_FALLBACK_SUFFIXES)]
        tag = f"{base['name']}{suffix}"
        if any(x["name"] == tag for x in out):
            tag = f"{base['name']}{len(out) + 1:02d}"
        out.append({
            "name": tag[:12],
            "brief": base["brief"],
            "cuts": list(base.get("cuts") or []),
            "elements": [],
        })
        idx += 1
    return out


def generate_themes(ylh_id: str, use_ai: bool = True, batch_count: int = BATCH_COUNT) -> Tuple[List[Dict[str, Any]], str]:
    """返回 (指定数量个主题, 来源 ai/fallback)。"""
    target_n = max(BATCH_COUNT, min(int(batch_count or BATCH_COUNT), MAX_BATCH_COUNT))
    details = _profile_text(ylh_id) if use_ai else ""
    if details:
        prompt = f"""你在给一个农业产业资源做短视频矩阵的分批规划。素材要分成 {target_n} 个制作批次，每批做 4 条视频。
请按下面的档案定 {target_n} 个互不重叠的批次主题，每批都要落在档案写到的真实要素上。
{details}

要求：
- {target_n} 个主题角度不同，例如设施现状、成本与交易方式、水电路与风险、产业方向与经营者，按这块资源实际有什么来定。
- 只能用档案写到的内容，写着“档案未写”的不许当成卖点，不许写收益、回本、补贴承诺。
- name 不超过 10 个字，不带标点；brief 一句话说这批讲什么；cuts 是这批 4 条视频各自的切入点；elements 是这批必须出现的档案要素。
只返回 JSON：{{"batches":[{{"name":"","brief":"","cuts":["","","",""],"elements":["",""]}}]}}"""
        try:
            import llm_router
            result = llm_router.complete_writing(prompt, json_mode=True, max_tokens=min(4000, 400 * target_n), timeout=90)
            data = _extract_json((result or {}).get("text") or "") or {}
            themes = [t for t in (_clean_theme(x) for x in (data.get("batches") or []) if isinstance(x, dict)) if t]
            names = {t["name"] for t in themes}
            if len(themes) >= target_n and len(names) >= target_n:
                return themes[:target_n], "ai"
            logger.warning(f"{ylh_id} 批次主题 AI 返回不完整，改用固定角度")
        except Exception as exc:
            logger.warning(f"{ylh_id} 批次主题 AI 失败，改用固定角度: {exc}")
    return _fallback_themes(target_n), "fallback"


def _new_batch(no: int, theme: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": f"batch_{no:02d}", "no": no, "name": theme["name"], "brief": theme["brief"],
        "cuts": theme.get("cuts") or [], "elements": theme.get("elements") or [],
        "folder": f"Batch_{no:02d}_{theme['name']}", "items": [], "runs": [],
    }


_IMPORT_DIR_RE = re.compile(r"^Batch_(?P<no>0[1-9]|[1-9]\d)_(?P<name>.+)$")


def _import_existing_batches(batch_root: Path) -> List[Dict[str, Any]]:
    """已经手工整理过的 Batch_0N_<主题> 文件夹，按原样登记成批次。"""
    found = []
    if not batch_root.is_dir():
        return found
    for d in sorted(batch_root.iterdir()):
        m = _IMPORT_DIR_RE.match(d.name)
        if d.is_dir() and m:
            name = m.group("name")
            found.append({
                **_new_batch(int(m.group("no")), {"name": name, "brief": f"围绕「{name}」讲，只用档案里写到的内容。"}),
                "folder": d.name,
                "_files": [f for f in sorted(d.iterdir()) if _media_ok(f)],
            })
    found.sort(key=lambda b: b["no"])
    return found[:MAX_BATCH_COUNT] if len(found) >= BATCH_COUNT else []


# ---------------------------------------------------------------- 视觉打标
def _frame_b64(path: Path) -> Optional[str]:
    try:
        import api_resource_management
        b64, _ = api_resource_management._media_to_image_b64(str(path))
        return b64
    except Exception as exc:
        logger.warning(f"取画面失败 {path.name}: {exc}")
        return None


def tag_material(path: Path, batches: List[Dict[str, Any]]) -> Dict[str, Any]:
    """看画面判断最贴哪个批次。返回 {"order": [批次序号按贴合度排序], "label": 画面短描述}；失败返回空 order。"""
    b64 = _frame_b64(path)
    if not b64:
        return {"order": [], "label": ""}
    menu = "\n".join(f"{b['no']}. {b['name']}：{b['brief']}" for b in batches)
    prompt = f"""这是一个农业资源的现场素材画面。下面是 {len(batches)} 个短视频制作批次：
{menu}
按画面内容判断它最适合放进哪个批次，并给出次选。label 用不超过 8 个字描述画面（如“蚕棚内景”“河湾水系”），不带标点。
只返回 JSON：{{"best":1,"second":2,"label":""}}"""
    try:
        import llm_router
        result = llm_router.complete_vision(prompt, [b64], max_tokens=200, json_mode=True, timeout=30)
        data = _extract_json((result or {}).get("text") or "") or {}
    except Exception as exc:
        logger.warning(f"素材打标失败 {path.name}: {exc}")
        return {"order": [], "label": ""}
    valid = [b["no"] for b in batches]
    order = []
    for key in ("best", "second"):
        try:
            no = int(data.get(key))
        except (TypeError, ValueError):
            continue
        if no in valid and no not in order:
            order.append(no)
    label = re.sub(r"[\\/:*?\"<>|\s，。、,.]+", "", str(data.get("label") or ""))[:8]
    return {"order": order, "label": label}


# ---------------------------------------------------------------- 分配
def _pick_batch(batches: List[Dict[str, Any]], order: List[int]) -> Optional[Dict[str, Any]]:
    open_batches = [b for b in batches if len(b["items"]) < MAX_PER_BATCH]
    if not open_batches:
        return None
    fewest = min(len(b["items"]) for b in open_batches)
    by_no = {b["no"]: b for b in open_batches}
    for no in order:
        b = by_no.get(no)
        if b and len(b["items"]) <= fewest + BALANCE_SLACK - 1:
            return b
    # 没有偏好，或偏好的批已经明显偏多：放进素材最少的批（同样少时按偏好顺序）
    ranked = sorted(open_batches, key=lambda b: (len(b["items"]), order.index(b["no"]) if b["no"] in order else 9, b["no"]))
    return ranked[0]


def _is_used(b: Dict[str, Any]) -> bool:
    """出过片的批次：素材已经被成片用过，内容冻结，后加的素材不再放进去。"""
    return bool(b.get("runs"))


def _unused(batches: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """还能自动接收新素材的批次。出过片的冻结；人工核对过的成交批次不再塞别的画面。"""
    return [b for b in batches if not _is_used(b) and not b.get("curated")]


def _assigned_shas(batches: List[Dict[str, Any]]) -> Dict[str, str]:
    return {it["sha256"]: b["id"] for b in batches for it in b["items"]}


def _retire_sliced_originals(batches: List[Dict[str, Any]], sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """有切片的原片退出批次。返回被移出的条目。"""
    sliced_parents = {slice_parent(s["name"]) for s in sources if s["kind"] == "slice"}
    retired = []
    for b in batches:
        if _is_used(b):
            continue
        keep = []
        for it in b["items"]:
            if it["kind"] == "video" and slice_parent(it["name"]) in sliced_parents:
                retired.append({**it, "from_batch": b["id"], "reason": "原片已切成片段，改用切片"})
            else:
                keep.append(it)
        b["items"] = keep
    return retired


def cut_slices(src: Path, slice_dir: Path, label_fn: Optional[Callable[[Path], str]] = None,
               seconds: float = SLICE_SECONDS, limit: int = MAX_SLICES_PER_VIDEO) -> List[Path]:
    """把一段视频切成互不重叠的片段，放进切片库。时长不够或切失败返回空列表。"""
    duration = probe_duration(src)
    if duration < MIN_SLICE_SOURCE:
        return []
    count = min(limit, int(duration // seconds))
    cut_duration = max(0.5, round(seconds - SLICE_GUARD_SECONDS, 2))
    parent = slice_parent(src.name)
    slice_dir.mkdir(parents=True, exist_ok=True)
    made: List[Path] = []
    for k in range(count):
        start = round(k * seconds, 1)
        tmp = slice_dir / f".tmp_{parent}_{k}.mp4"
        cmd = [FFMPEG_BIN, "-y", "-v", "error", "-ss", f"{start:.2f}", "-t", f"{cut_duration:.2f}", "-i", str(src),
               "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
               "-movflags", "+faststart", str(tmp)]
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=300)
        except Exception as exc:
            logger.warning(f"切片失败 {src.name} @{start}s: {exc}")
            tmp.unlink(missing_ok=True)
            continue
        label = ""
        if label_fn:
            try:
                label = label_fn(tmp)
            except Exception:
                label = ""
        final = slice_dir / f"SLICE_{parent}__{start}s_{label or f'片段{k + 1:02d}'}.mp4"
        if final.exists():
            tmp.unlink(missing_ok=True)
        else:
            os.replace(tmp, final)
        made.append(final)
    return made


def _materialize(paths: Dict[str, Path], batches: List[Dict[str, Any]], dry_run: bool) -> Dict[str, int]:
    """按清单给每个批次文件夹放硬链接；文件夹里不在清单、但和本档案素材同内容的文件移到 _已移出。"""
    stats = {"linked": 0, "relinked": 0, "moved_out": 0, "copied": 0}
    media, batch_root = paths["media"], paths["batch_root"]
    for b in batches:
        folder = batch_root / b["folder"]
        wanted = {}
        for it in b["items"]:
            wanted[it["name"]] = it
        if not dry_run:
            folder.mkdir(parents=True, exist_ok=True)
        existing = {f.name: f for f in folder.iterdir()} if folder.is_dir() else {}
        for name, it in wanted.items():
            src = media / it["source"]
            dst = folder / name
            if dst.exists():
                try:
                    if os.path.samefile(src, dst):
                        continue
                except OSError:
                    pass
                if sha256_file(dst) != it["sha256"]:
                    dst = folder / f"{Path(name).stem}_{it['sha256'][:6]}{Path(name).suffix}"
                    it["name"] = dst.name
                    if dst.exists():
                        continue
                else:
                    stats["relinked"] += 1  # 同内容的拷贝换成硬链接
            else:
                stats["linked"] += 1
            if dry_run:
                continue
            tmp = folder / f".link_{name}"
            tmp.unlink(missing_ok=True)
            try:
                os.link(src, tmp)
            except OSError:
                shutil.copy2(src, tmp)
                stats["copied"] += 1
            os.replace(tmp, dst)
        keep_names = {it["name"] for it in b["items"]}
        managed = {it["sha256"] for bb in batches for it in bb["items"]}
        for name, f in existing.items():
            if name in keep_names or not _media_ok(f):
                continue
            try:
                digest = sha256_file(f)
            except OSError:
                continue
            # 只挪本档案素材的副本；不认识的文件留在原处不动。
            source_shas = {s for s in managed} | set(b.get("_known_shas") or [])
            if digest not in source_shas:
                continue
            stats["moved_out"] += 1
            if dry_run:
                continue
            out_dir = batch_root / RETIRED_DIR / b["folder"]
            out_dir.mkdir(parents=True, exist_ok=True)
            target = out_dir / name
            if target.exists():
                target = out_dir / f"{f.stem}_{datetime.now().strftime('%H%M%S')}{f.suffix}"
            shutil.move(str(f), str(target))
    return stats


def _batch_lock(ylh_id: str) -> threading.Lock:
    with _SYNC_LOCKS_GUARD:
        return _SYNC_LOCKS.setdefault(ylh_id, threading.Lock())


def _estimate_target_batches(
    media: Path,
    sources: List[Dict[str, Any]],
    allow_slice: bool,
    target_batches: Optional[int],
) -> int:
    if target_batches is not None:
        return max(BATCH_COUNT, min(int(target_batches), MAX_BATCH_COUNT))
    # 存量中小地块（现有素材<=4*16且视频数较少）默认保持 4 批不变化；
    # 当未切片视频+图片规模足够支撑多批（>=128）或超出 4 批最大容量（>64）时自动扩批至最多 16 批。
    sliced_parents = {slice_parent(s["name"]) for s in sources if s["kind"] == "slice"}
    non_raw = [s for s in sources if s["kind"] != "video" or slice_parent(s["name"]) not in sliced_parents]
    if len(non_raw) <= BATCH_COUNT * MAX_PER_BATCH and sum(1 for s in non_raw if s["kind"] == "video") < 8:
        return BATCH_COUNT
    potential = 0
    for s in non_raw:
        if s["kind"] == "video" and allow_slice:
            dur = probe_duration(media / s["source"])
            if dur >= MIN_SLICE_SOURCE:
                potential += min(MAX_SLICES_PER_VIDEO, int(dur // SLICE_SECONDS))
            else:
                potential += 1
        else:
            potential += 1
    if potential >= MAX_BATCH_COUNT * MIN_PER_BATCH:
        return MAX_BATCH_COUNT
    if potential > BATCH_COUNT * MAX_PER_BATCH:
        return max(BATCH_COUNT, min(MAX_BATCH_COUNT, potential // MIN_PER_BATCH))
    return BATCH_COUNT


def sync_resource_batches(ylh_id: str, use_ai: bool = True, allow_slice: bool = True,
                          dry_run: bool = False,
                          tagger: Optional[Callable[[Path, List[Dict[str, Any]]], Dict[str, Any]]] = None,
                          target_batches: Optional[int] = None,
                          per_batch_min: Optional[int] = None,
                          ) -> Dict[str, Any]:
    """把档案的对外素材同步进制作批次（默认 4 批，大库支持扩至 16 批）。可以反复调用，已分好的素材不会挪动。

    后加的素材（含切片）只放进还没出过片的批次；出过片的批次内容冻结。

    dry_run=True 只算结果不落盘、不切片、不调用模型（切片数按时长估算）。
    """
    ylh = sanitize_ylh(ylh_id)
    paths = _paths(ylh)
    media = paths["media"]
    if not media.is_dir():
        return {"success": False, "ylh_id": ylh, "error": "没有公开素材目录"}
    if dry_run:
        use_ai = False
    tag = tagger or (tag_material if use_ai else None)
    min_need = max(MIN_PER_BATCH, min(int(per_batch_min or MIN_PER_BATCH), MAX_PER_BATCH))

    file_lock = contextlib.nullcontext() if dry_run else _FileLock(paths["manifest"])
    with _batch_lock(ylh), file_lock:
        manifest = load_manifest(ylh)
        created = manifest is None
        report: Dict[str, Any] = {"success": True, "ylh_id": ylh, "dry_run": dry_run, "created": created,
                                  "added": [], "sliced": [], "retired": [], "unplaced": []}
        sources = scan_sources(media)
        by_sha = {s["sha256"]: s for s in sources}

        if created:
            imported = _import_existing_batches(paths["batch_root"])
            if imported:
                batches = []
                for b in imported:
                    files = b.pop("_files")
                    known = []
                    for f in files:
                        digest = sha256_file(f)
                        known.append(digest)
                        src = by_sha.get(digest)
                        if src and digest not in _assigned_shas(batches + [b]):
                            b["items"].append({**src, "name": f.name, "added_at": _now(), "via": "imported"})
                    b["_known_shas"] = known
                    batches.append(b)
                manifest = {"ylh_id": ylh, "version": 1, "themes_source": "imported", "created_at": _now(),
                            "batches": batches}
            else:
                if not sources:
                    return {**report, "success": False, "error": "还没有对外素材，等上传后再分批"}
                want_batches = _estimate_target_batches(media, sources, allow_slice, target_batches)
                themes, origin = generate_themes(ylh, use_ai=use_ai, batch_count=want_batches)
                manifest = {"ylh_id": ylh, "version": 1, "themes_source": origin, "created_at": _now(),
                            "batches": [_new_batch(i + 1, t) for i, t in enumerate(themes)]}
        batches: List[Dict[str, Any]] = manifest["batches"]

        # 清单里的文件已被删掉的，移出清单
        for b in batches:
            gone = [it["sha256"] for it in b["items"] if it["sha256"] not in by_sha]
            if gone:  # 正本删了：批次文件夹里留下的硬链接也要移出
                b["_known_shas"] = list(b.get("_known_shas") or []) + gone
            b["items"] = [it for it in b["items"] if it["sha256"] in by_sha]
            for it in b["items"]:
                it["source"] = by_sha[it["sha256"]]["source"]

        report["retired"] += _retire_sliced_originals(batches, sources)
        sliced_parents = {slice_parent(s["name"]) for s in sources if s["kind"] == "slice"}

        def place(src: Dict[str, Any], via: str) -> bool:
            order: List[int] = []
            if tag:
                order = tag(media / src["source"], batches).get("order") or []
            fresh = _unused(batches)
            target = _pick_batch(fresh, order)
            if not target:
                reason = "没出过片的批次都满了" if fresh else "没有还能接收新素材的批次，新素材留在素材库"
                report["unplaced"].append({"name": src["name"], "reason": reason})
                return False
            target["items"].append({**src, "added_at": _now(), "via": via})
            report["added"].append({"name": src["name"], "batch": target["id"], "via": via})
            return True

        assigned = _assigned_shas(batches)
        for src in sources:
            if src["sha256"] in assigned:
                continue
            if src["kind"] == "video" and slice_parent(src["name"]) in sliced_parents:
                continue  # 原片已有切片，只用切片
            place(src, "new")

        # 不够的批次从长视频切片补齐：先切还在批次里的原片（切完原片退出），再切没进批次的
        def short_batches():
            return [b for b in _unused(batches) if len(b["items"]) < min_need]

        if allow_slice and short_batches():
            candidates = []
            used_shas = {it["sha256"] for b in batches if _is_used(b) for it in b["items"]}
            for s in sources:
                if s["kind"] != "video" or slice_parent(s["name"]) in sliced_parents:
                    continue
                if s["sha256"] in used_shas:
                    continue  # 出过片的批次里的原片不切
                dur = probe_duration(media / s["source"])
                if dur >= MIN_SLICE_SOURCE:
                    candidates.append((dur, s))
            candidates.sort(key=lambda x: -x[0])
            for dur, s in candidates:
                needy = short_batches()
                if not needy:
                    break
                holder = next((b for b in batches if any(it["sha256"] == s["sha256"] for it in b["items"])), None)
                expected = min(MAX_SLICES_PER_VIDEO, int(dur // SLICE_SECONDS))
                if dry_run:
                    report["sliced"].append({"source": s["name"], "slices": expected, "estimated": True})
                    if holder:
                        holder["items"] = [it for it in holder["items"] if it["sha256"] != s["sha256"]]
                    for k in range(expected):
                        fake = {"source": f"{SLICE_DIR}/SLICE_{slice_parent(s['name'])}__{k * SLICE_SECONDS}s_预估.mp4",
                                "name": f"SLICE_{slice_parent(s['name'])}__{k * SLICE_SECONDS}s_预估.mp4",
                                "sha256": f"dry_{s['sha256'][:12]}_{k}", "kind": "slice"}
                        dest = _pick_batch(short_batches() or _unused(batches), [])
                        if dest:
                            dest["items"].append(fake)
                    continue
                label_fn = None
                if tag:
                    label_fn = lambda p: tag(p, batches).get("label") or ""  # noqa: E731
                made = cut_slices(media / s["source"], paths["slices"], label_fn=label_fn)
                if not made:
                    continue
                sliced_parents.add(slice_parent(s["name"]))
                if holder:
                    holder["items"] = [it for it in holder["items"] if it["sha256"] != s["sha256"]]
                    report["retired"].append({"name": s["name"], "from_batch": holder["id"], "reason": "原片已切成片段，改用切片"})
                report["sliced"].append({"source": s["name"], "slices": len(made)})
                for p in made:
                    digest = sha256_file(p)
                    entry = {"source": str(p.relative_to(media)), "name": p.name, "sha256": digest, "kind": "slice"}
                    sources.append(entry)
                    by_sha[digest] = entry
                    order = tag(p, batches).get("order") if tag else []
                    needy_nos = [b["no"] for b in short_batches()]
                    # 先补缺的批次：偏好里有缺的批就放那里，否则放最缺的批；都不缺了再按偏好放
                    if needy_nos:
                        pref = [n for n in (order or []) if n in needy_nos] or needy_nos
                        dest = _pick_batch([b for b in batches if b["no"] in needy_nos], pref)
                    else:
                        dest = _pick_batch(_unused(batches), order or ([holder["no"]] if holder else []))
                    if dest:
                        dest["items"].append({**entry, "added_at": _now(), "via": "slice"})
                        report["added"].append({"name": p.name, "batch": dest["id"], "via": "slice"})
                    else:
                        report["unplaced"].append({"name": p.name, "reason": f"全部 {len(batches)} 个批次都满了"})

        stats = _materialize(paths, batches, dry_run)
        for b in batches:
            b.pop("_known_shas", None)
        manifest["updated_at"] = _now()
        if not dry_run:
            _write_manifest(paths["manifest"], manifest)
        report["files"] = stats
        report["themes_source"] = manifest.get("themes_source")
        report["batches"] = [_batch_summary(b) for b in batches]
        report["manifest"] = str(paths["manifest"])
        return report


def _batch_summary(b: Dict[str, Any]) -> Dict[str, Any]:
    n = len(b["items"])
    if n >= MIN_PER_BATCH:
        status, label = "ready", "就绪"
    elif n >= USABLE_PER_BATCH:
        status, label = "thin", f"可用（偏少，建议再补 {MIN_PER_BATCH - n} 个）"
    else:
        status, label = "short", f"素材不足（差 {USABLE_PER_BATCH - n} 个才能做 4 条）"
    kinds = [it["kind"] for it in b["items"]]
    return {"id": b["id"], "no": b["no"], "name": b["name"], "folder": b["folder"], "count": n,
            "videos": kinds.count("video"), "slices": kinds.count("slice"), "images": kinds.count("image"),
            "status": status, "status_label": label}


# ---------------------------------------------------------------- 给路径A用
def batch_angle(ylh_id: str, batch_id: str) -> Optional[Dict[str, Any]]:
    """批次主题，格式和路径A的 THEME_ANGLES 一样。"""
    try:
        manifest = load_manifest(sanitize_ylh(ylh_id))
    except BatchError:
        return None
    for b in (manifest or {}).get("batches") or []:
        if b["id"] == batch_id:
            return {"name": b["name"], "brief": b["brief"], "cuts": list(b.get("cuts") or []),
                    "elements": list(b.get("elements") or []), "batch": True}
    return None


def is_batch_theme(theme: Any) -> bool:
    return bool(re.fullmatch(r"batch_(?:0[1-9]|[1-9]\d)", str(theme or "")))


def batch_media_paths(ylh_id: str, batch_id: str) -> List[str]:
    """批次文件夹里的素材路径（硬链接），按清单顺序。"""
    ylh = sanitize_ylh(ylh_id)
    manifest = load_manifest(ylh)
    if not manifest:
        raise BatchError(f"{ylh} 还没有分批")
    paths = _paths(ylh)
    for b in manifest["batches"]:
        if b["id"] == batch_id:
            out = []
            for it in b["items"]:
                p = paths["batch_root"] / b["folder"] / it["name"]
                if not p.is_file():
                    p = paths["media"] / it["source"]  # 硬链接缺了就用正本
                if p.is_file():
                    out.append(str(p))
            return out
    raise BatchError(f"{ylh} 没有批次 {batch_id}")


def record_batch_run(ylh_id: str, batch_id: str, run_id: str, run_no: Any = None) -> None:
    try:
        ylh = sanitize_ylh(ylh_id)
        paths = _paths(ylh)
    except BatchError:
        return
    with _FileLock(paths["manifest"]):
        manifest = load_manifest(ylh)
        if not manifest:
            return
        for b in manifest["batches"]:
            if b["id"] == batch_id:
                b.setdefault("runs", []).append({"run_id": run_id, "run_no": run_no, "at": _now()})
        _write_manifest(paths["manifest"], manifest)


def list_batches(ylh_id: str, grade: Optional[Callable[[List[Path]], Dict[str, Dict[str, Any]]]] = None) -> Dict[str, Any]:
    """页面用：每个批次的主题、素材、可用状态和推荐的下一批。grade 用路径A防重台账给素材定状态。"""
    try:
        ylh = sanitize_ylh(ylh_id)
    except BatchError as exc:
        return {"success": False, "error": str(exc), "batches": []}
    manifest = load_manifest(ylh)
    if not manifest:
        return {"success": True, "ylh_id": ylh, "has_batches": False, "batches": []}
    out = []
    for b in manifest["batches"]:
        try:
            media_paths = batch_media_paths(ylh, b["id"])
        except BatchError:
            media_paths = []
        states: Dict[str, Dict[str, Any]] = {}
        if grade and media_paths:
            try:
                states = grade([Path(p) for p in media_paths])
            except Exception as exc:
                logger.warning(f"批次素材状态判定失败: {exc}")
        counts = {"free": 0, "warn": 0, "blocked": 0, "overlap": 0, "copy": 0}
        for p in media_paths:
            counts[(states.get(p) or {}).get("state", "free")] = counts.get((states.get(p) or {}).get("state", "free"), 0) + 1
        summary = _batch_summary(b)
        if b.get("scene_pack"):
            summary["status"] = "ready"
            summary["status_label"] = "视频加照片"
        elif b.get("curated"):
            summary["status"] = "ready"
            summary["status_label"] = "四镜已核对"
        usable = counts["free"] + counts["warn"]
        if b.get("runs") and usable < USABLE_PER_BATCH:
            summary["status"], summary["status_label"] = "used", "已用完"
        elif summary["status"] != "short" and usable < USABLE_PER_BATCH:
            summary["status"], summary["status_label"] = "short", f"可用素材只剩 {usable} 个"
        out.append({**summary, "brief": b["brief"], "cuts": b.get("cuts") or [], "elements": b.get("elements") or [],
                    "curated": bool(b.get("curated")), "deal_index": b.get("deal_index"),
                    "scene_pack": b.get("scene_pack") or None,
                    "media": media_paths, "usable": usable, "states": counts, "runs": b.get("runs") or []})
    default = next((x["id"] for x in out if not x["runs"] and not x.get("curated") and x["usable"] >= USABLE_PER_BATCH), None)
    if not default:
        ready = [x for x in out if not x.get("curated") and x["usable"] >= USABLE_PER_BATCH]
        default = max(ready, key=lambda x: x["usable"])["id"] if ready else None
    return {"success": True, "ylh_id": ylh, "has_batches": True, "themes_source": manifest.get("themes_source"),
            "updated_at": manifest.get("updated_at"), "batches": out, "default_batch_id": default}


def schedule_sync(ylh_id: str, delay: float = SYNC_DEBOUNCE_SECONDS) -> bool:
    """上传后调用：同一档案连续上传时只在最后一次之后跑一遍，后台执行，不拖慢上传。"""
    try:
        ylh = sanitize_ylh(ylh_id)
    except BatchError:
        return False

    def run():
        _PENDING_TIMERS.pop(ylh, None)
        try:
            result = sync_resource_batches(ylh)
            logger.info(f"{ylh} 自动分批完成：新增 {len(result.get('added') or [])} 个，切片 {len(result.get('sliced') or [])} 段")
        except Exception as exc:
            logger.error(f"{ylh} 自动分批失败: {exc}")

    old = _PENDING_TIMERS.pop(ylh, None)
    if old:
        old.cancel()
    timer = threading.Timer(delay, run)
    timer.daemon = True
    _PENDING_TIMERS[ylh] = timer
    timer.start()
    return True
