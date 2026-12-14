"""路径A 防重台账：一个资源分多次生成时，保证素材、标题、话题、文案都不重复。

规则：
- 素材（只看路径A自己的真实图片和视频，不掺其他模块）：按内容哈希认同一文件；
  切片和原片按来源时间段判重（画面重叠算重复）。按成片的发布状态分三档：
  已发布（含平台定时）→ 算用过，不能再选；已核销未发布 → 可以再选，但要提示；
  只生成未核销 / 已作废 → 不算用过。分配时先用没用过的，不够再用后两档。
  同一批四条之间素材始终互不重复。
- 标题、文案、口播、画面钩子：归一化后完全相同或字符二元组相似度达到阈值算重复。
- 文案和口播里，整句（归一化后不少于 8 个字）不能和其他视频重复。
- 话题：除品牌标签外，单个标签也不能重复。
- 历史来自本台账，加上 publish_tasks、mix_jobs、发布记录、知识库和核销台账（只读）。
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

DATA_DIR = Path.home() / ".openclaw" / "skills" / "find-agri-info-workflow" / "data" / "matrix_publish"
LEDGER_FILE = DATA_DIR / "real_shot_dedup_ledger.json"

TITLE_SIMILARITY_LIMIT = 0.5
COPY_SIMILARITY_LIMIT = 0.5
HOOK_SIMILARITY_LIMIT = 0.5
MIN_SENTENCE_CHARS = 8
# 这些标签可以每条都带，其余标签在同一资源内只能出现一次。
BRAND_TAGS = {"芋灵辉农业", "灵辉说农业", "灵辉农业风控"}
MAX_FILES_PER_VIDEO = 4
# 旧版核销只记了文件名。按旧版选镜头的算法，原片最多用到前 10 秒。
LEGACY_RAW_USED_SECONDS = 10.0
UNKNOWN_DURATION = 86400.0
TOPICS_PER_VIDEO = 5
# 模板默认标签里的地名，别的地方的资源不能带。
DEFAULT_PLACE_WORDS = ("成都", "青白江", "川西")
SERICULTURE_TAGS = ("桑园转让", "蚕桑基地", "养蚕创业", "蚕桑产业", "桑园出租", "桑园承包", "蚕桑养殖", "桑蚕养殖",
                    "养蚕大棚", "蚕棚转让", "桑树种植", "蚕茧收购", "订单农业", "养蚕致富", "桑林套种", "蚕桑项目")

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
SLICE_RE = re.compile(r"^SLICE_(?P<parent>.+?)__(?P<start>\d+(?:\.\d+)?)s_")
RAW_RE = re.compile(r"^(?P<parent>.+?_现场视频_\d+)")
DELETED_STATUSES = {"已删除", "deleted"}
# 成片的发布状态 → 素材占用档位
PUBLISHED_STATUSES = {"已发布", "已手动发布", "平台定时发布中", "发布中", "执行中"}
VERIFIED_STATUSES = {"待发布", "已核销·可发布", "排期中", "浏览器发布失败", "发布失败", "审核拦截"}
LEVEL_PUBLISHED, LEVEL_VERIFIED, LEVEL_DRAFT = "published", "verified", "draft"
_LEVEL_RANK = {LEVEL_DRAFT: 1, LEVEL_VERIFIED: 2, LEVEL_PUBLISHED: 3}


class DedupError(Exception):
    """防重不通过。conflicts 是给前端看的逐条原因。"""

    def __init__(self, message: str, conflicts: Optional[List[Dict[str, Any]]] = None):
        super().__init__(message)
        self.conflicts = conflicts or []


# ---------------------------------------------------------------- 文本判重
def normalize_text(value: Any) -> str:
    text = re.sub(r"#\S+", "", str(value or ""))
    return re.sub(r"[\W_]+", "", text).lower()


def _bigrams(text: str) -> set:
    return {text[i:i + 2] for i in range(len(text) - 1)} or ({text} if text else set())


def similarity(a: Any, b: Any) -> float:
    na, nb = normalize_text(a), normalize_text(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ga, gb = _bigrams(na), _bigrams(nb)
    return len(ga & gb) / len(ga | gb)


def parse_tags(raw: Any) -> List[str]:
    if isinstance(raw, (list, tuple)):
        items = [str(x) for x in raw]
    else:
        text = str(raw or "")
        items = re.findall(r"#([^\s,，、|｜#'\"\[\]]+)", text) if "#" in text else re.split(r"[\s,，、|｜]+", text)
    return [t.strip().lstrip("#") for t in items if t and t.strip().lstrip("#")]


def spec_script(spec: Dict[str, Any]) -> str:
    clauses = spec.get("clauses")
    return "。".join(str(c) for c in clauses) if isinstance(clauses, (list, tuple)) else ""


def spec_hook(spec: Dict[str, Any]) -> str:
    return " ".join(str(spec.get(k) or "") for k in ("hook_line1", "hook_line2")).strip()


def split_sentences(*texts: Any) -> Dict[str, str]:
    """{归一化句子: 原句}。太短的句子（如“随时看地”）不算重复。"""
    out: Dict[str, str] = {}
    for text in texts:
        for part in re.split(r"[。！？!?；;\n]+", re.sub(r"#\S+", "", str(text or ""))):
            key = normalize_text(part)
            if len(key) >= MIN_SENTENCE_CHARS:
                out.setdefault(key, part.strip())
    return out


# ---------------------------------------------------------------- 台账读写
class _Locked:
    """跨进程独占锁。Studio 和定时任务可能同时碰台账。"""

    def __init__(self, ledger: Path):
        self.path = ledger.with_suffix(".lock")

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "w")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def _read_ledger(ledger: Path) -> Dict[str, Any]:
    if not ledger.exists():
        return {"resources": {}, "hash_cache": {}}
    # 台账损坏时必须报错：当成空台账会放行所有重复。
    data = json.loads(ledger.read_text(encoding="utf-8"))
    data.setdefault("resources", {})
    data.setdefault("hash_cache", {})
    return data


def _write_ledger(ledger: Path, data: Dict[str, Any]) -> None:
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    fd, tmp = tempfile.mkstemp(dir=str(ledger.parent), prefix=".dedup_", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, ledger)


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


# ---------------------------------------------------------------- 素材身份
def sha256_of(path: Path, cache: Optional[Dict[str, Any]] = None) -> str:
    st = path.stat()
    key = f"{path}|{st.st_size}|{int(st.st_mtime)}"
    if cache is not None and key in cache:
        return cache[key]
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    if cache is not None:
        cache[key] = digest
    return digest


def source_span(name: str, duration: float = 0.0) -> Optional[Tuple[str, float, float]]:
    """返回 (来源原片, 起始秒, 结束秒)。图片返回 None。"""
    if Path(name).suffix.lower() not in VIDEO_EXTS:
        return None
    # 读不出时长时按整段算，宁可多拦，不能漏掉重叠。
    length = duration if duration > 0 else UNKNOWN_DURATION
    m = SLICE_RE.match(name)
    if m:
        start = float(m.group("start"))
        return m.group("parent"), start, start + length
    m = RAW_RE.match(name)
    if m:
        return m.group("parent"), 0.0, length
    return Path(name).stem, 0.0, length


OVERLAP_TOLERANCE_SECONDS = 0.05


def _overlaps(a: Tuple[str, float, float], b: Tuple[str, float, float]) -> bool:
    if a[0] != b[0]:
        return False
    return (min(a[2], b[2]) - max(a[1], b[1])) > OVERLAP_TOLERANCE_SECONDS


def describe_material(path: Path, probe=None, cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    duration = 0.0
    if path.suffix.lower() in VIDEO_EXTS and probe:
        try:
            duration = float(probe(path) or 0.0)
        except Exception:
            duration = 0.0
    span = source_span(path.name, duration)
    return {
        "path": str(path),
        "name": path.name,
        "sha256": sha256_of(path, cache),
        "span": list(span) if span else None,
    }


# ---------------------------------------------------------------- 历史
def _history_record(title="", copy_text="", script="", topic="", origin="", hook="") -> Dict[str, Any]:
    return {"title": title or "", "copywriting": copy_text or "", "script": script or "", "hook": hook or "",
            "tags": parse_tags(topic), "origin": origin}


def _belongs_to(row: Dict[str, Any], ylh_id: str) -> bool:
    if row.get("ylh_id") == ylh_id:
        return True
    return ylh_id in str(row.get("video_path") or "")


def _is_path_a(row: Dict[str, Any], ylh_id: str) -> bool:
    """路径A（真实资源实拍）的任务：任务号 pub_<编号>_… 或混剪任务号 job_<编号>_douyin4…。"""
    low = ylh_id.lower()
    rid, jid = str(row.get("id") or "").lower(), str(row.get("job_id") or "").lower()
    return rid.startswith(f"pub_{low}_") or jid.startswith(f"job_{low}_douyin4")


def _max_level(*levels: Optional[str]) -> Optional[str]:
    found = [lv for lv in levels if lv]
    return max(found, key=lambda lv: _LEVEL_RANK[lv]) if found else None


def publish_state(ylh_id: str, data_dir: Path) -> Dict[str, Dict[str, str]]:
    """按成片路径、文件名、标题汇总发布状态：published / verified。没记录的就是只生成未核销。"""
    state: Dict[str, Dict[str, str]] = {"path": {}, "name": {}, "title": {}}

    def bump(level: Optional[str], video_path: Any = "", title: Any = ""):
        if not level:
            return
        for kind, key in (("path", str(video_path or "")), ("name", Path(str(video_path or "")).name),
                          ("title", str(title or "").strip())):
            if key:
                state[kind][key] = _max_level(state[kind].get(key), level)

    tasks = _read_json(data_dir / "publish_tasks.json", [])
    for row in tasks if isinstance(tasks, list) else []:
        if not isinstance(row, dict) or not _belongs_to(row, ylh_id):
            continue
        status = str(row.get("status") or "")
        if row.get("video_id") or status in PUBLISHED_STATUSES:
            level = LEVEL_PUBLISHED
        elif row.get("quality_confirmed") or row.get("materials_written_off") or status in VERIFIED_STATUSES \
                or status.startswith("已核销"):
            level = LEVEL_VERIFIED
        else:
            level = None
        bump(level, row.get("video_path"), row.get("title"))

    log_path = data_dir / "browser_publish_records.jsonl"
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and _belongs_to(row, ylh_id) and (row.get("success") is True or row.get("video_id")):
                bump(LEVEL_PUBLISHED, row.get("video_path"), row.get("title"))

    kb = _read_json(data_dir / "matrix_video_knowledge_base.json", {})
    videos = kb.get("videos") if isinstance(kb, dict) else kb
    videos = videos.values() if isinstance(videos, dict) else (videos or [])
    for row in videos:
        if isinstance(row, dict) and row.get("ylh_id") == ylh_id:
            bump(LEVEL_PUBLISHED, row.get("video_path"), row.get("title"))
    return state


def video_level(state: Dict[str, Dict[str, str]], video_path: Any = "", title: Any = "") -> str:
    """一条成片的档位；没有任何核销或发布记录就是 draft。"""
    vp = str(video_path or "")
    return _max_level(state["path"].get(vp) if vp else None,
                      state["name"].get(Path(vp).name) if vp else None,
                      state["title"].get(str(title or "").strip())) or LEVEL_DRAFT


def collect_history(ylh_id: str, ledger: Path, data_dir: Path) -> Dict[str, Any]:
    """汇总该资源用过的文案和素材。素材只收路径A自己的，并带上档位（level）。"""
    records: List[Dict[str, Any]] = []
    materials: List[Dict[str, Any]] = []
    data = _read_ledger(ledger)
    state = publish_state(ylh_id, data_dir)

    for run in (data["resources"].get(ylh_id) or {}).get("runs", []):
        if run.get("status") == "released":
            continue
        for video in run.get("videos", []):
            if video.get("released"):
                continue
            records.append(_history_record(video.get("title"), video.get("copywriting"), video.get("script"),
                                           video.get("tags"), f"第{run.get('run_no')}次生成", video.get("hook")))
            level = video_level(state, video.get("video_path"), video.get("title"))
            for mat in video.get("materials", []):
                materials.append({**mat, "level": level,
                                  "origin": f"第{run.get('run_no')}次生成《{str(video.get('title'))[:14]}》"})

    def add_row(row: Dict[str, Any], origin: str, path_a: bool):
        if str(row.get("status") or "") in DELETED_STATUSES:
            return
        title = row.get("title") or ""
        if title:
            records.append(_history_record(title, row.get("copywriting"), spec_script(row), row.get("topic"), origin,
                                           spec_hook(row)))
        if not path_a:
            return  # 其他模块的素材不算路径A的占用
        level = video_level(state, row.get("video_path"), title)
        for item in row.get("selected_materials") or []:
            materials.append({"path": str(item), "name": Path(str(item)).name, "origin": f"{origin}《{title[:14]}》",
                              "legacy": True, "level": level})

    tasks = _read_json(data_dir / "publish_tasks.json", [])
    for row in tasks if isinstance(tasks, list) else []:
        if isinstance(row, dict) and _belongs_to(row, ylh_id):
            add_row(row, "发布任务", _is_path_a(row, ylh_id))

    jobs = _read_json(data_dir / "mix_jobs.json", {})
    for job_id, job in (jobs.items() if isinstance(jobs, dict) else []):
        if not isinstance(job, dict) or ylh_id.lower() not in str(job_id).lower():
            continue
        job_is_a = str(job_id).lower().startswith(f"job_{ylh_id.lower()}_douyin4")
        for row in (job.get("params") or {}).get("rows") or []:
            if isinstance(row, dict):
                add_row(row, "混剪任务", job_is_a)
        for row in (job.get("result") or {}).get("results") or []:
            if isinstance(row, dict):
                add_row(row, "混剪任务", job_is_a)

    # 发布记录是发布时实际提交的文字。任务归档、任务被覆盖后，这里仍然留着。
    # 发布失败的也算：片子已经做出来了，这段文字不能再用来做新片。
    log_path = data_dir / "browser_publish_records.jsonl"
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("title") and _belongs_to(row, ylh_id):
                caption = str(row.get("topic") or "")
                records.append(_history_record(row["title"], re.sub(r"#\S+", "", caption).strip(), "", caption, "发布记录"))

    kb = _read_json(data_dir / "matrix_video_knowledge_base.json", {})
    videos = kb.get("videos") if isinstance(kb, dict) else kb
    videos = videos.values() if isinstance(videos, dict) else (videos or [])
    for row in videos:
        if isinstance(row, dict) and row.get("ylh_id") == ylh_id and row.get("title"):
            records.append(_history_record(row.get("title"), row.get("copywriting"), "", row.get("topic"), "已发布视频"))

    written_off = _read_json(data_dir / "real_shot_written_off_materials.json", {})
    items = written_off.get("items") if isinstance(written_off, dict) else {}
    for key, entry in (items or {}).items():
        if not isinstance(entry, dict) or "/" in key:
            continue
        # 旧记录的 ylh_id 可能是空的，再看路径和文件名。
        owner = str(entry.get("ylh_id") or "")
        if owner != ylh_id and not (not owner and ylh_id in f"{entry.get('path')}{entry.get('filename')}{key}"):
            continue
        level = _max_level(LEVEL_VERIFIED, video_level(state, "", entry.get("promo_title")))
        materials.append({"path": entry.get("path") or key, "name": entry.get("filename") or key,
                          "origin": f"已核销《{str(entry.get('promo_title') or '')[:14]}》", "legacy": True,
                          "level": level})
        if entry.get("promo_title"):
            records.append(_history_record(entry["promo_title"], origin="已核销成片"))

    return {"records": _merge_records(records), "materials": materials}


def _merge_records(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """同一条视频会出现在多处，按标题合并、互相补缺。同标题但文字不同的分开留，一条都不能丢。"""
    merged: List[Dict[str, Any]] = []
    by_title: Dict[str, List[Dict[str, Any]]] = {}
    for rec in records:
        key = normalize_text(rec.get("title"))
        same_title = by_title.setdefault(key, []) if key else []
        for cur in same_title:
            if all(not cur.get(f) or not rec.get(f) or normalize_text(cur[f]) == normalize_text(rec[f])
                   for f in ("copywriting", "script", "hook")):
                for field in ("copywriting", "script", "hook"):
                    cur[field] = cur.get(field) or rec.get(field) or ""
                cur["tags"] = list(dict.fromkeys(list(cur.get("tags") or []) + list(rec.get("tags") or [])))
                break
        else:
            entry = dict(rec)
            merged.append(entry)
            if key:
                same_title.append(entry)
    return merged


# ---------------------------------------------------------------- 文案检查
def _check_text_pair(idx, field, label, value, other, origin, limit) -> Optional[Dict[str, Any]]:
    if not value or not other:
        return None
    score = similarity(value, other)
    if score < limit:
        return None
    kind = "完全相同" if score >= 1.0 else f"相似度 {score:.0%}"
    return {"video": idx + 1, "field": field,
            "message": f"第{idx + 1}条{label}与{origin}{kind}：《{str(other)[:24]}》"}


def check_specs(specs: List[Dict[str, Any]], history: Dict[str, Any]) -> List[Dict[str, Any]]:
    """检查本批规格：既查批内，也查历史。返回冲突，空列表表示通过。"""
    conflicts: List[Dict[str, Any]] = []
    prior = list(history.get("records") or [])
    used_tags: Dict[str, str] = {}
    for rec in prior:
        for tag in rec.get("tags") or []:
            used_tags.setdefault(tag, f"《{str(rec.get('title'))[:14]}》")

    fields = [("title", "标题", TITLE_SIMILARITY_LIMIT), ("copywriting", "文案", COPY_SIMILARITY_LIMIT),
              ("script", "口播", COPY_SIMILARITY_LIMIT), ("hook", "画面钩子", HOOK_SIMILARITY_LIMIT)]
    seen: List[Dict[str, Any]] = []
    for idx, spec in enumerate(specs):
        cur = {"title": spec.get("title") or "", "copywriting": spec.get("copywriting") or "", "script": spec_script(spec),
               "hook": spec_hook(spec)}
        own_sentences = split_sentences(cur["copywriting"], cur["script"])
        for rec, origin in [(r, r.get("origin") or "历史") for r in prior] + [(s, f"本批第{s['_i'] + 1}条") for s in seen]:
            for field, label, limit in fields:
                hit = _check_text_pair(idx, field, label, cur[field], rec.get(field), origin, limit)
                if hit:
                    conflicts.append(hit)
            for key in own_sentences.keys() & split_sentences(rec.get("copywriting"), rec.get("script")).keys():
                conflicts.append({"video": idx + 1, "field": "copywriting",
                                  "message": f"第{idx + 1}条有整句与{origin}重复：《{own_sentences[key][:24]}》"})
        for tag in parse_tags(spec.get("topic")):
            if tag in BRAND_TAGS:
                continue
            if tag in used_tags:
                conflicts.append({"video": idx + 1, "field": "topic",
                                  "message": f"第{idx + 1}条话题 #{tag} 已用于{used_tags[tag]}"})
            else:
                used_tags[tag] = f"本批第{idx + 1}条"
        tag_count = len(parse_tags(spec.get("topic")))
        if tag_count < TOPICS_PER_VIDEO:
            conflicts.append({"video": idx + 1, "field": "topic",
                              "message": f"第{idx + 1}条不重复的话题只有 {tag_count} 个，需要 {TOPICS_PER_VIDEO} 个，请手动补充"})
        seen.append({**cur, "_i": idx})
    return conflicts


def _tag_pool(places: List[str]) -> List[str]:
    subjects = [
        # 基础农业与土地流转（保留原 14 词优先级）
        "土地流转", "租地", "找地", "包地", "农业创业", "农村创业", "家庭农场", "种养结合",
        "农业项目", "农村好地", "返乡创业", "农业投资", "土地转让", "现代农业",
        # 集体建设用地 / 产业用地
        "集体建设用地", "产业用地", "文旅产业用地", "农文旅用地", "建设用地出租", "建设用地转让",
        "农村集体用地", "合规建设用地", "点状供地", "产业园区用地", "乡村产业园", "闲置资产盘活",
        "村集体资产", "集体土地流转", "农庄用地",
        # 文旅康养 / 民宿露营
        "文旅康养", "乡村文旅", "康养基地", "康养度假", "田园康养", "森林康养",
        "精品民宿", "乡村民宿", "民宿选址", "民宿投资", "露营基地", "精致露营",
        "户外营地", "野奢露营", "亲子营地", "度假农庄", "田园综合体", "文旅度假区",
        # 企业会所 / 院落 / 团建
        "企业会所", "私享院落", "企业接待基地", "商务农庄", "私家农庄", "共享农庄",
        "院落出租", "庭院经济", "团建基地", "户外团建", "农家院落", "林盘院落",
        "精品农庄", "生态庄园", "高端农庄",
        # 乡村研学 / 农旅体验
        "乡村研学", "研学基地", "自然教育", "农耕研学", "研学营地", "农旅融合",
        "休闲农业", "生态观光", "采摘园", "亲子农场", "田园体验", "科普农庄",
        "农耕体验园", "劳动教育基地",
        # 农业招商 / 实勘选址 / 合作方式
        "农业招商", "文旅招商", "乡村招商", "园区招商", "项目招商", "地块招商",
        "资产招商", "实体招商", "地块实勘", "土地详勘", "实勘档案", "选址考察",
        "实地看地", "业主直租", "整租合作", "分块合作", "联营合作", "资产转让",
        # 配套条件 / 微度假业态
        "水电路齐全", "三通一平", "独栋配套", "大车直达", "交通便利", "绿化配套",
        "景观水系", "林地生态", "特色农庄", "乡村振兴项目", "乡村创业基地", "农业产业园",
        "现代农庄", "生态农业", "农旅项目", "乡创基地", "乡村微度假", "近郊度假", "周末微度假",
    ]
    pool = [f"{place}{subject}" for place in places for subject in subjects]
    return list(dict.fromkeys(pool + subjects))


def repair_topics(specs: List[Dict[str, Any]], history: Dict[str, Any], places: Optional[List[str]] = None,
                  extra_tags: Optional[List[str]] = None) -> int:
    """把重复标签换成未用过的标签并补足 5 个，返回替换个数。标题和文案不自动改。"""
    used = {t for rec in history.get("records") or [] for t in rec.get("tags") or []}
    pool = list(dict.fromkeys(list(extra_tags or []) + _tag_pool([p for p in (places or []) if p])))
    replaced = 0
    foreign = [w for w in DEFAULT_PLACE_WORDS if places and not any(w in p for p in places)]
    for spec in specs:
        result: List[str] = []
        for tag in parse_tags(spec.get("topic")):
            if tag in result:
                continue
            is_foreign = any(w in tag for w in foreign)
            if not is_foreign and (tag in BRAND_TAGS or tag not in used):
                result.append(tag)
                continue
            fresh = next((c for c in pool if c not in used and c not in result), None)
            if fresh:
                result.append(fresh)
                replaced += 1
        for candidate in pool:
            if len(result) >= TOPICS_PER_VIDEO:
                break
            if candidate not in used and candidate not in result:
                result.append(candidate)
        result = result[:TOPICS_PER_VIDEO]
        used.update(tag for tag in result if tag not in BRAND_TAGS)
        spec["topic"] = " ".join(f"#{tag}" for tag in result)
    return replaced


def exclusion_prompt(history: Dict[str, Any], limit: int = 100) -> str:
    """给 AI 的禁用清单，让它第一次就写出不重复的内容。"""
    records = history.get("records") or []
    if not records:
        return ""
    titles = [str(r.get("title")) for r in records if r.get("title")][-limit:]
    tags = sorted({t for r in records for t in r.get("tags") or [] if t not in BRAND_TAGS})
    copies = [str(r.get("copywriting"))[:40] for r in records if r.get("copywriting")][-24:]
    lines = ["", "【防重硬性要求】以下内容该资源已用过，这次必须写全新角度，标题、开头、口播都不能相近："]
    lines += [f"- 已用标题：{t}" for t in titles]
    lines += [f"- 已用文案开头：{c}" for c in copies]
    lines += [f"- 已用画面钩子：{h}" for h in dict.fromkeys(str(r.get("hook")) for r in records if r.get("hook"))]
    if tags:
        lines.append("- 已用话题（一个都不能再用，品牌标签 #芋灵辉农业 除外）：" + " ".join(f"#{t}" for t in tags))
    return "\n".join(lines)


# ---------------------------------------------------------------- 素材检查和分配
def _history_spans(history: Dict[str, Any], probe=None) -> List[Dict[str, Any]]:
    """把历史素材整理成 {hash, name, span, origin}。文件已不在时只比文件名。"""
    out = []
    for mat in history.get("materials") or []:
        name = mat.get("name") or Path(str(mat.get("path") or "")).name
        span = mat.get("span")
        if mat.get("legacy"):
            path = Path(str(mat.get("path") or ""))
            duration = 0.0
            if path.is_file() and probe and path.suffix.lower() in VIDEO_EXTS:
                try:
                    duration = float(probe(path) or 0.0)
                except Exception:
                    duration = 0.0
            if name.startswith("SLICE_"):
                span = source_span(name, duration or 30.0)
            elif path.suffix.lower() in VIDEO_EXTS:
                # 旧版只用了原片开头，不能把整条都算掉。
                span = source_span(name, min(duration or LEGACY_RAW_USED_SECONDS, LEGACY_RAW_USED_SECONDS))
        out.append({"sha256": mat.get("sha256"), "path": mat.get("path"), "name": name,
                    "span": tuple(span) if span else None, "origin": mat.get("origin") or "历史",
                    "level": mat.get("level") or LEVEL_PUBLISHED})
    return out


SLICED_ORIGINAL_REASON = "原片已切成片段，改用切片"


def classify_materials(paths: List[Path], history: Dict[str, Any], probe=None,
                       cache: Optional[Dict[str, Any]] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """返回 (可选素材, 不可选素材及原因)。

    已发布成片用过的不可选；已核销未发布用过的可选但带 warning；只生成未核销的不算用过。
    本批内部重复或画面重叠的，只留第一个。可选素材带 rank：0 没用过，1 只生成过，2 已核销未发布。
    """
    prior = _history_spans(history, probe)
    prior_hashes: Dict[str, Dict[str, Any]] = {}
    prior_names: Dict[str, Dict[str, Any]] = {}

    def keep_worst(table, key, item):
        if key and (key not in table or _LEVEL_RANK[item["level"]] > _LEVEL_RANK[table[key]["level"]]):
            table[key] = item

    for item in prior:
        if not item.get("sha256") and item.get("path") and Path(str(item["path"])).is_file():
            try:
                item["sha256"] = sha256_of(Path(str(item["path"])), cache)
            except OSError:
                pass
        keep_worst(prior_hashes, item.get("sha256"), item)
        keep_worst(prior_names, item["name"], item)

    fresh: List[Dict[str, Any]] = []
    blocked: List[Dict[str, Any]] = []
    described = [describe_material(p, probe, cache) for p in sorted(set(paths), key=lambda x: x.name)]
    described.sort(key=lambda m: (m["span"][0], m["span"][1]) if m["span"] else ("~", 0.0))
    # 同一段原片既有整段又有切片时只用切片：整段从 0 秒覆盖到结尾，留着会把切片全挤掉。
    sliced_parents = {m["span"][0] for m in described if m["span"] and SLICE_RE.match(m["name"])}
    for mat in described:
        span = tuple(mat["span"]) if mat["span"] else None
        if span and span[0] in sliced_parents and not SLICE_RE.match(mat["name"]):
            blocked.append({**mat, "reason": SLICED_ORIGINAL_REASON})
            continue
        hits = [h for h in (prior_hashes.get(mat["sha256"]), prior_names.get(mat["name"])) if h]
        if span:
            hits += [item for item in prior if item.get("span") and _overlaps(span, item["span"])]
        worst = max(hits, key=lambda h: _LEVEL_RANK[h["level"]]) if hits else None

        def describe(h):
            same = h["name"] == mat["name"] or h.get("sha256") == mat["sha256"]
            return f"已用于{h['origin']}" if same else f"和 {h['name'][:34]} 画面重叠，已用于{h['origin']}"

        reason = ""
        if worst and worst["level"] == LEVEL_PUBLISHED:
            reason = describe(worst) + "（已发布）"
        if not reason:
            for other in fresh:
                if other["sha256"] == mat["sha256"]:
                    reason = f"和本批 {other['name'][:34]} 是同一文件"
                    break
                if span and other["span"] and _overlaps(span, tuple(other["span"])):
                    reason = f"和本批 {other['name'][:34]} 画面重叠"
                    break
        if reason:
            blocked.append({**mat, "reason": reason})
            continue
        item = {**mat, "rank": 0}
        if worst:
            item["rank"] = _LEVEL_RANK[worst["level"]]
            if worst["level"] == LEVEL_VERIFIED:
                item["warning"] = describe(worst) + "（已核销，还没发布）"
        fresh.append(item)
    return fresh, blocked


def allocate_materials(fresh: List[Dict[str, Any]], video_count: int) -> List[List[Dict[str, Any]]]:
    """把可选素材分给每条视频，互不重叠。先分视频片段，再分图片；同类里先用没用过的。"""
    if len(fresh) < video_count:
        raise DedupError(f"可用素材只有 {len(fresh)} 个，至少要 {video_count} 个才能做 {video_count} 条不重复的视频")
    groups: List[List[Dict[str, Any]]] = [[] for _ in range(video_count)]
    by_rank = lambda m: m.get("rank", 0)  # noqa: E731  sorted 是稳定排序，同档保持原顺序
    clips = sorted((m for m in fresh if Path(m["path"]).suffix.lower() in VIDEO_EXTS), key=by_rank)
    images = sorted((m for m in fresh if Path(m["path"]).suffix.lower() not in VIDEO_EXTS), key=by_rank)
    for mat in clips + images:
        target = min(groups, key=len)
        if len(target) >= MAX_FILES_PER_VIDEO:
            break  # 多出来的留给下一次，不占用
        target.append(mat)
    return groups


def material_warnings(groups: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    return [{"video": i + 1, "name": m["name"], "message": f"第{i + 1}条用到 {m['name'][:40]}：{m['warning']}"}
            for i, group in enumerate(groups) for m in group if m.get("warning")]


# ---------------------------------------------------------------- 一次生成的生命周期
def next_run_no(ylh_id: str, ledger: Path = LEDGER_FILE) -> int:
    runs = (_read_ledger(ledger)["resources"].get(ylh_id) or {}).get("runs", [])
    return max([int(r.get("run_no") or 0) for r in runs] + [0]) + 1


def _assign_pinned_groups(pinned_groups: List[List[Path]], history: Dict[str, Any], probe, cache) -> Tuple[List[List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """按调用方锁死的顺序用画面。缺文件、已发布重叠、组间重叠都记成冲突，不另选。"""
    flat: List[Path] = []
    conflicts: List[Dict[str, Any]] = []
    for idx, group in enumerate(pinned_groups):
        for path in group:
            if path.is_file():
                flat.append(path)
            else:
                conflicts.append({"video": idx + 1, "field": "material", "message": f"锁定画面不存在：{path.name}"})
    fresh, blocked = classify_materials(flat, history, probe, cache)
    fresh_by = {m["path"]: m for m in fresh}
    blocked_by = {m["path"]: m for m in blocked}
    groups: List[List[Dict[str, Any]]] = []
    for idx, group in enumerate(pinned_groups):
        chosen: List[Dict[str, Any]] = []
        for path in group:
            key = str(path)
            if not path.is_file():
                continue
            if key in blocked_by:
                conflicts.append({"video": idx + 1, "field": "material", "message": f"{path.name[:40]}：{blocked_by[key]['reason']}"})
                continue
            mat = fresh_by.get(key)
            if not mat:
                conflicts.append({"video": idx + 1, "field": "material", "message": f"锁定画面没能通过防重：{path.name[:40]}"})
                continue
            chosen.append(mat)
        groups.append(chosen)
    return groups, conflicts


def plan_run(ylh_id: str, specs: List[Dict[str, Any]], media: List[Path], theme: str = "", probe=None,
             places: Optional[List[str]] = None, extra_tags: Optional[List[str]] = None,
             ledger: Path = LEDGER_FILE, data_dir: Path = DATA_DIR,
             pinned_groups: Optional[List[List[Any]]] = None) -> Dict[str, Any]:
    """生成前的总闸。全部通过才占用素材，否则抛 DedupError，什么都不写。

    pinned_groups 有值时按每条视频锁死的文件占用，不再用 media 重新分配。
    """
    pinned: Optional[List[List[Path]]] = None
    if pinned_groups is not None:
        if len(pinned_groups) != len(specs) or any(not group for group in pinned_groups):
            raise DedupError("锁定画面和成片条数对不上")
        pinned = [[Path(p) for p in group] for group in pinned_groups]
    elif not media:
        raise DedupError("没有选素材，无法保证不重复")
    with _Locked(ledger):
        data = _read_ledger(ledger)
        history = collect_history(ylh_id, ledger, data_dir)
        repair_topics(specs, history, places, extra_tags)
        conflicts = check_specs(specs, history)
        if pinned is not None:
            groups, pin_conflicts = _assign_pinned_groups(pinned, history, probe, data["hash_cache"])
            conflicts.extend(pin_conflicts)
            blocked = []
        else:
            fresh, blocked = classify_materials(media, history, probe, data["hash_cache"])
            try:
                groups = allocate_materials(fresh, len(specs))
            except DedupError as exc:
                conflicts.append({"video": 0, "field": "material", "message": str(exc)})
                conflicts += [{"video": 0, "field": "material", "message": f"{m['name'][:40]}：{m['reason']}"} for m in blocked]
                groups = []
        if conflicts:
            raise DedupError(f"防重未通过，共 {len(conflicts)} 处重复，已停止生成", conflicts)

        resource = data["resources"].setdefault(ylh_id, {"runs": []})
        run_no = max([int(r.get("run_no") or 0) for r in resource["runs"]] + [0]) + 1
        now = datetime.now().isoformat(timespec="seconds")
        run = {
            "run_id": f"{ylh_id.lower()}_r{run_no:02d}_{datetime.now().strftime('%Y%m%d%H%M%S')}",
            "run_no": run_no, "status": "reserved", "theme": theme, "created_at": now, "updated_at": now,
            "skipped_materials": [{"name": m["name"], "reason": m["reason"]} for m in blocked],
            "material_warnings": material_warnings(groups),
            "videos": [{
                "index": i + 1, "title": s.get("title") or "", "copywriting": s.get("copywriting") or "",
                "script": spec_script(s), "hook": spec_hook(s), "tags": parse_tags(s.get("topic")), "materials": groups[i],
            } for i, s in enumerate(specs)],
        }
        resource["runs"].append(run)
        _write_ledger(ledger, data)
    return {"run_id": run["run_id"], "run_no": run_no, "groups": groups,
            "skipped_materials": run["skipped_materials"], "material_warnings": run["material_warnings"]}


def _update_run(ylh_id: str, run_id: str, mutate, ledger: Path) -> bool:
    with _Locked(ledger):
        data = _read_ledger(ledger)
        for run in (data["resources"].get(ylh_id) or {}).get("runs", []):
            if run.get("run_id") == run_id:
                mutate(run)
                run["updated_at"] = datetime.now().isoformat(timespec="seconds")
                _write_ledger(ledger, data)
                return True
    return False


def mark_video_rendered(ylh_id: str, run_id: str, index: int, video_path: str, ledger: Path = LEDGER_FILE) -> bool:
    """每出一条就记下来。之后就算这批中断，这条的文案和素材也不再归还。"""
    def mutate(run):
        for video in run.get("videos", []):
            if video.get("index") == index:
                video["video_path"] = video_path
    return _update_run(ylh_id, run_id, mutate, ledger)


def mark_generated(ylh_id: str, run_id: str, results: List[Dict[str, Any]], ledger: Path = LEDGER_FILE) -> bool:
    def mutate(run):
        run["status"] = "generated"
        for video, res in zip(run.get("videos", []), results):
            video["video_path"] = res.get("video_path") or ""
    return _update_run(ylh_id, run_id, mutate, ledger)


def release_run(ylh_id: str, run_id: str, reason: str = "", keep_rendered: bool = True, ledger: Path = LEDGER_FILE) -> bool:
    """归还一批。默认只还没出片的；已出片的文件还在，文案和素材继续算用过。
    keep_rendered=False 只给手动归还用，由调用方先确认这批没进发布流程。"""
    def mutate(run):
        kept = 0
        for video in run.get("videos", []):
            if keep_rendered and video.get("video_path"):
                kept += 1
            else:
                video["released"] = True
        run["status"] = "partial" if kept else "released"
        run["release_reason"] = reason
    return _update_run(ylh_id, run_id, mutate, ledger)


def release_video(video_path: str, ledger: Path = LEDGER_FILE) -> bool:
    """成片被删除后归还它占用的素材。只认完整路径，匹配不上就不动。"""
    if not video_path or not ledger.exists():
        return False
    with _Locked(ledger):
        data = _read_ledger(ledger)
        for resource in data["resources"].values():
            for run in resource.get("runs", []):
                for video in run.get("videos", []):
                    if video.get("video_path") == video_path and not video.get("released"):
                        video["released"] = True
                        video["released_at"] = datetime.now().isoformat(timespec="seconds")
                        _write_ledger(ledger, data)
                        return True
    return False


_GRADE_HASH_MEMO: Dict[str, str] = {}  # 素材列表每次都要算，进程内记住


def grade_media(ylh_id: str, media: List[Path], probe=None, ledger: Path = LEDGER_FILE,
                data_dir: Path = DATA_DIR) -> Dict[str, Dict[str, Any]]:
    """素材列表用：按生成时同一套规则给每个素材定状态，只查不占。

    返回 {路径: {"state": "blocked"|"warn"|"free", "note": 原因或提示, "rank": 0/1/2}}。
    同一文件的副本（分批库里拷过去的切片）标 "copy"，和别的素材画面重叠的标 "overlap"，都不算可用数量。
    """
    history = collect_history(ylh_id, ledger, data_dir)
    cache = _GRADE_HASH_MEMO
    if ledger.exists():
        cache.update(_read_ledger(ledger)["hash_cache"])
    out: Dict[str, Dict[str, Any]] = {}
    first_by_hash: Dict[str, Path] = {}
    unique: List[Path] = []
    for path in media:  # 按传入顺序留第一个，后面同内容的算副本
        digest = sha256_of(path, cache)
        if digest in first_by_hash:
            out[str(path)] = {"state": "copy", "note": f"和 {first_by_hash[digest].name[:34]} 是同一文件", "rank": 3}
            continue
        first_by_hash[digest] = path
        unique.append(path)
    fresh, blocked = classify_materials(unique, history, probe, cache)
    for m in fresh:
        out[m["path"]] = {"state": "warn" if m.get("warning") else "free", "note": m.get("warning", ""),
                          "rank": m.get("rank", 0)}
    for m in blocked:
        reason = m["reason"]
        if "是同一文件" in reason or reason == SLICED_ORIGINAL_REASON:
            state = "copy"
        else:
            state = "overlap" if reason.startswith("和本批") else "blocked"
        out[m["path"]] = {"state": state, "note": m["reason"], "rank": 3}
    return out


def preview_status(ylh_id: str, specs: List[Dict[str, Any]], media: List[Path], probe=None,
                   places: Optional[List[str]] = None, extra_tags: Optional[List[str]] = None,
                   ledger: Path = LEDGER_FILE, data_dir: Path = DATA_DIR) -> Dict[str, Any]:
    """预览时只查不占：提前告诉用户哪里重复、素材还够不够。"""
    history = collect_history(ylh_id, ledger, data_dir)
    repaired = repair_topics(specs, history, places, extra_tags)
    conflicts = check_specs(specs, history)
    info: Dict[str, Any] = {"conflicts": conflicts, "topics_repaired": repaired, "history_count": len(history["records"])}
    if media:
        cache = _read_ledger(ledger)["hash_cache"] if ledger.exists() else {}
        fresh, blocked = classify_materials(media, history, probe, cache)
        info.update({
            "fresh_count": len(fresh), "needed": len(specs), "enough": len(fresh) >= len(specs),
            "unused_count": len([m for m in fresh if not m.get("rank")]),
            "blocked": [{"name": m["name"], "reason": m["reason"]} for m in blocked],
            "warnings": material_warnings(allocate_materials(fresh, len(specs))) if len(fresh) >= len(specs) else [],
        })
    return info


def list_runs(ylh_id: str, ledger: Path = LEDGER_FILE) -> List[Dict[str, Any]]:
    runs = (_read_ledger(ledger)["resources"].get(ylh_id) or {}).get("runs", [])
    return [{
        "run_id": r.get("run_id"), "run_no": r.get("run_no"), "status": r.get("status"), "theme": r.get("theme"),
        "created_at": r.get("created_at"), "release_reason": r.get("release_reason", ""),
        "skipped_materials": r.get("skipped_materials", []), "material_warnings": r.get("material_warnings", []),
        "videos": [{"index": v.get("index"), "title": v.get("title"), "tags": v.get("tags"),
                    "materials": [m.get("name") for m in v.get("materials", [])],
                    "video_path": v.get("video_path", ""), "released": bool(v.get("released"))}
                   for v in r.get("videos", [])],
    } for r in runs]
