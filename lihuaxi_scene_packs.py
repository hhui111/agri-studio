"""梨花溪后期混剪：成交四批之外的 94 条。

每条 4 个镜头，视频和照片混用，同一条里视频不超过 3 段。
航拍 65 条、地面 29 条。口播只讲画面里的景物，不另报价格。
选中一批只合成这一条。
"""
from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import lihuaxi_deals
import resource_batches

YLH = lihuaxi_deals.YLH
THEME = "lihua_scene"

_AIR_LOCS = ["湖边", "楼顶", "高处", "林冠", "坡顶", "水岸", "溪旁", "湾心", "云下", "山脊", "廊外", "檐角", "远空", "回环", "中轴", "北岸", "南岸", "东岸", "西岸", "上空", "外围", "内湾"]
_AIR_SIGHTS = ["白楼", "湖面", "树冠", "草坪", "弯道", "屋檐", "阳台", "连廊", "倒影", "远山", "云影", "花树", "环线", "主路", "楼群", "屋脊", "天际", "桥影", "岛影", "滩涂", "柳线", "松线", "花带", "水线"]
_GROUND_LOCS = ["门口", "路边", "树下", "坡下", "院内", "亭边", "道旁", "坪边", "阶前", "栏边", "椅旁", "灯下", "转角", "尽头", "入口", "墙根"]
_GROUND_SIGHTS = ["木门", "沥青", "帐篷", "木栈", "土坡", "岗亭", "路灯", "座椅", "石阶", "围墙", "空地", "台地", "餐棚", "咖啡座", "木屋"]

_AIR_PLAN = [(3, 1)] * 53 + [(1, 3)] * 12
_GROUND_PLAN = [(2, 2)] * 20 + [(1, 3)] * 9

_SUBJECTS = [
    "租地", "找地", "农业项目", "返乡创业", "农业投资", "现代农业", "产业用地", "文旅产业用地",
    "农文旅用地", "建设用地出租", "农村集体用地", "合规建设用地", "产业园区用地", "乡村产业园",
    "闲置资产盘活", "村集体资产", "集体土地流转", "农庄用地", "文旅康养", "乡村文旅", "康养基地",
    "康养度假", "田园康养", "森林康养", "精品民宿", "乡村民宿", "民宿选址", "民宿投资", "露营基地",
    "精致露营", "户外营地", "野奢露营", "亲子营地", "度假农庄", "田园综合体", "文旅度假区",
    "企业会所", "私享院落", "企业接待基地", "商务农庄", "私家农庄", "共享农庄", "院落出租",
    "庭院经济", "团建基地", "户外团建", "农家院落", "林盘院落", "精品农庄", "生态庄园", "高端农庄",
    "乡村研学", "研学基地", "自然教育", "农耕研学", "研学营地", "农旅融合", "休闲农业", "生态观光",
    "亲子农场", "田园体验", "科普农庄", "农耕体验园", "劳动教育基地", "农业招商", "文旅招商",
    "乡村招商", "园区招商", "项目招商", "地块招商", "资产招商", "实体招商", "选址考察", "实地看地",
    "业主直租", "分块合作", "联营合作", "景观水系", "林地生态", "特色农庄",
    "乡村振兴项目", "乡村创业基地", "农业产业园", "现代农庄", "生态农业", "农旅项目", "乡创基地",
    "乡村微度假", "近郊度假", "周末微度假",
]
_DEAL_TAGS = {
    "新津土地出租", "梨花溪文旅", "整园招租", "乡村度假", "新津现房", "梨花溪民宿",
    "集体建设用地", "康养项目", "新津净地", "梨花溪土地", "红本建地", "文旅用地",
    "梨花溪营地", "新津文旅", "玻璃咖啡厅", "乡村会所",
}
_BAD_TAG = ("转让", "出售", "变卖", "卖地", "包地", "桑", "蚕", "青白江", "大车", "水电路", "整租")
_VOICES = ("sichuan_real_platform", "sichuan_real_master", "sichuan_real_policy")
_EDITABLE = lihuaxi_deals._EDITABLE


def _pairs(locs: Sequence[str], sights: Sequence[str], need: int) -> List[Tuple[str, str]]:
    """按互质步长取搭配，连续 8 句里的地点和景物都会换。"""
    grid = [(loc, sight) for sight in sights for loc in locs]
    total = len(grid)
    if total < need:
        raise RuntimeError(f"景物搭配只有 {total} 组，需要 {need}")
    stride = len(locs) + 1
    return [grid[(step * stride) % total] for step in range(need)]


def _air_pairs() -> List[Tuple[str, str]]:
    return _pairs(_AIR_LOCS, _AIR_SIGHTS, len(_AIR_PLAN) * 8)


def _ground_pairs() -> List[Tuple[str, str]]:
    return _pairs(_GROUND_LOCS, _GROUND_SIGHTS, len(_GROUND_PLAN) * 8)


def _topic_pool() -> List[str]:
    places = ["新津", "成都", "四川", "梨花溪"]
    pool: List[str] = []
    seen = set(_DEAL_TAGS)

    def add(tag: str) -> None:
        if not tag or tag in seen or any(word in tag for word in _BAD_TAG):
            return
        seen.add(tag)
        pool.append(tag)

    for place in places:
        for subject in _SUBJECTS:
            add(f"{place}{subject}")
    for subject in _SUBJECTS:
        add(subject)
    need = (len(_AIR_PLAN) + len(_GROUND_PLAN)) * 4
    if len(pool) < need:
        raise RuntimeError(f"可用话题只有 {len(pool)} 个，需要 {need}")
    return pool


def _token_words() -> List[str]:
    heads = "松柏枫柳桃梨竹梅兰荷菊杏槐榆杉樟楠榕柚柿杨梧棕芭蕉桂椿棠"
    tails = "林岸湾滩坡坪桥亭廊阶溪泉潭径荫影渚洲浦边口心头角侧前后左右"
    return [head + tail for head in heads for tail in tails]


def _clauses(pairs: Sequence[Tuple[str, str]], token: str) -> List[str]:
    lines = []
    for index, (loc, sight) in enumerate(pairs[:7]):
        mark = token[index * 2:index * 2 + 2]
        if index % 2 == 0:
            lines.append(f"{mark}处，{loc}旁边就是{sight}。")
        else:
            lines.append(f"{mark}处，{sight}留在{loc}一侧。")
    lines.append(f"这镜记着{token}。")
    return lines


def _tags_for(index: int, pool: Sequence[str]) -> str:
    chunk = pool[index * 4:(index + 1) * 4]
    return " ".join(f"#{tag}" for tag in chunk) + " #芋灵辉农业"


def build_spec(batch_no: int, pack: Dict[str, Any], topics: str) -> Dict[str, Any]:
    """一条混剪的口播。pairs 是这 8 句用的景物，不报价格。"""
    pairs = [tuple(pair) for pair in pack["pairs"]]
    token = "".join(_token_words()[pack["index"] * 8: pack["index"] * 8 + 8])
    loc, sight = pairs[0]
    loc2, sight2 = pairs[1]
    loc3, sight3 = pairs[2]
    loc4, sight4 = pairs[3]
    kind = pack["kind"]
    slug = "航拍" if kind == "air" else "地面"
    clips, photos = pack["clips"], pack["photos"]
    voice = _VOICES[(batch_no - 5) % len(_VOICES)]
    spec = {
        "id": f"promo_{batch_no:02d}",
        "theme": THEME,
        "locked_copy": True,
        "filename": f"{YLH}_场景{batch_no:02d}_{slug}.mp4",
        "cover_name": f"{YLH}_场景{batch_no:02d}_封面.jpg",
        "matrix_doc_filename": f"{YLH}_场景{batch_no:02d}_{slug}.mp4",
        "voice": voice,
        "bgm": "",
        "theme_rgb": (14, 165, 164) if kind == "air" else (180, 83, 9),
        "accent_rgb": (254, 243, 199),
        "title": f"{token[:8]}",
        "copywriting": f"{token[:8]}后面还有{token[8:12]}。",
        "topic": topics,
        "first_comment": f"【{YLH}】这一条是{loc}和{sight}。评论区留言，或私信约看。",
        "wx_title": f"{token[8:16]}"[:22],
        "wx_copywriting": f"{token[8:16]}换到{loc4}{sight4}。",
        "wx_first_comment": f"编号 {YLH}。{loc}、{sight}这一条可以约看。",
        "wx_topic": " ".join(topics.split()[:3]),
        "top_pill": f"{'园区航拍' if kind == 'air' else '地面实景'} | 视频{clips}段照片{photos}张",
        "hook_line1": f"{token[:4]}在前",
        "hook_line2": f"{token[4:8]}在后",
        "shot2_badges": [loc, sight, f"视频{clips}照片{photos}"],
        "card_title": "园区航拍" if kind == "air" else "地面实景",
        "card_rows": [("画面", loc, False), ("同时", sight, False), ("素材", f"{clips}段视频{photos}张照片", True)],
        "cta_badge_line1": f"▸ 评论区留【{loc}】◂",
        "cta_badge_line2": "私信约看这一条",
        "clauses": _clauses(pairs, token),
        **lihuaxi_deals._ACCOUNTS,
    }
    return spec


def is_scene_batch(ylh_id: str, theme: str) -> bool:
    if str(ylh_id or "") != YLH or not resource_batches.is_batch_theme(theme):
        return False
    manifest = resource_batches.load_manifest(YLH)
    if not manifest:
        return False
    for batch in manifest.get("batches") or []:
        if batch.get("id") == theme and batch.get("scene_pack"):
            return True
    return False


def pack_batch(theme: str, custom: Optional[Sequence[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """选中一个混剪批次时，只出这一条，镜头顺序跟清单一致。"""
    manifest = resource_batches.load_manifest(YLH)
    batch = next((item for item in (manifest or {}).get("batches") or [] if item.get("id") == theme), None)
    if not batch or not batch.get("scene_pack"):
        raise FileNotFoundError(f"{theme} 不是混剪批次")
    pool = _topic_pool()
    index = int(batch["scene_pack"]["index"])
    spec = build_spec(int(batch["no"]), batch["scene_pack"], _tags_for(index, pool))
    user = custom[0] if isinstance(custom, Sequence) and custom and isinstance(custom[0], dict) else {}
    for key in _EDITABLE:
        if user.get(key):
            spec[key] = user[key]
    paths = resource_batches.batch_media_paths(YLH, theme)
    if len(paths) != 4:
        raise FileNotFoundError(f"{theme} 应有 4 个镜头，实际 {len(paths)} 个")
    spec["_pinned_media"] = list(paths)
    spec["theme"] = THEME
    spec["locked_copy"] = True
    return [spec]


def _entry(path: Path, media: Path, kind: str) -> Dict[str, Any]:
    return {
        "source": path.relative_to(media).as_posix(),
        "name": path.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "kind": kind,
        "added_at": datetime.now().isoformat(timespec="seconds"),
        "via": "scene_pack",
    }


def _image_kind(name: str) -> str:
    upper = name.upper()
    if "地面" in name or "现场" in name or "IMG_" in upper:
        return "ground"
    return "air"


def _take(pool: List[Dict[str, Any]], count: int) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for item in pool:
        grouped.setdefault(item.get("parent") or "", []).append(item)
    for parent, items in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if parent and len(items) >= count:
            chosen = items[:count]
            for item in chosen:
                pool.remove(item)
            return chosen
    if len(pool) < count:
        raise RuntimeError(f"素材不够，还要 {count} 个，只剩 {len(pool)} 个")
    chosen = pool[:count]
    del pool[:count]
    return chosen


def _interleave(clips: List[Dict[str, Any]], photos: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if len(clips) == 3 and len(photos) == 1:
        return [clips[0], clips[1], photos[0], clips[2]]
    if len(clips) == 2 and len(photos) == 2:
        return [clips[0], photos[0], clips[1], photos[1]]
    if len(clips) == 1 and len(photos) == 3:
        return [clips[0], photos[0], photos[1], photos[2]]
    raise RuntimeError(f"无法混合 {len(clips)} 段视频和 {len(photos)} 张照片")


def _collect(media: Path, reserved: set) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    air: List[Dict[str, Any]] = []
    ground: List[Dict[str, Any]] = []
    for path in sorted((media / resource_batches.SLICE_DIR).iterdir()):
        match = resource_batches.SLICE_RE.match(path.name)
        if not match or path.name in reserved or not path.is_file():
            continue
        item = _entry(path, media, "slice")
        item["parent"] = match.group("parent")
        (ground if "现场视频" in path.name else air).append(item)
    air_photos: List[Dict[str, Any]] = []
    ground_photos: List[Dict[str, Any]] = []
    for path in sorted((media / "images").iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
            continue
        if path.name.startswith(("UNUSED_", ".")) or ".bak" in path.name:
            continue
        item = _entry(path, media, "image")
        (ground_photos if _image_kind(path.name) == "ground" else air_photos).append(item)
    return air, ground, air_photos, ground_photos


def _new_batches(media: Path, reserved: set) -> List[Dict[str, Any]]:
    air, ground, air_photos, ground_photos = _collect(media, reserved)
    if (len(air), len(ground), len(air_photos), len(ground_photos)) != (171, 49, 89, 67):
        raise RuntimeError(
            f"素材数量对不上：航拍切片 {len(air)}、地面切片 {len(ground)}、航拍照片 {len(air_photos)}、地面照片 {len(ground_photos)}"
        )
    plans = [("air", plan, air, air_photos, _air_pairs()) for plan in _AIR_PLAN]
    plans += [("ground", plan, ground, ground_photos, _ground_pairs()) for plan in _GROUND_PLAN]
    # plans above reuses the same pair list incorrectly. Build properly below.
    del plans
    batches = []
    air_pairs = _air_pairs()
    ground_pairs = _ground_pairs()
    jobs = [("air", clips_n, photos_n) for clips_n, photos_n in _AIR_PLAN]
    jobs += [("ground", clips_n, photos_n) for clips_n, photos_n in _GROUND_PLAN]
    for index, (kind, clips_n, photos_n) in enumerate(jobs):
        clip_pool = air if kind == "air" else ground
        photo_pool = air_photos if kind == "air" else ground_photos
        pair_pool = air_pairs if kind == "air" else ground_pairs
        seq = index - len(_AIR_PLAN) if kind == "ground" else index
        chosen = _interleave(_take(clip_pool, clips_n), _take(photo_pool, photos_n))
        for item in chosen:
            item.pop("parent", None)
        batch_no = 5 + index
        slug = "航拍" if kind == "air" else "地面"
        label = f"{slug}{seq + 1:02d}"
        batches.append({
            "id": f"batch_{batch_no:02d}",
            "no": batch_no,
            "name": label,
            "brief": f"{'园区航拍' if kind == 'air' else '地面实景'}，{clips_n}段视频配{photos_n}张照片，合成 1 条。",
            "cuts": [],
            "elements": [],
            "folder": f"Batch_{batch_no:02d}_{label}",
            "items": chosen,
            "runs": [],
            "curated": True,
            "scene_pack": {
                "kind": kind,
                "clips": clips_n,
                "photos": photos_n,
                "seq": seq + 1,
                "index": index,
                "pairs": [list(pair) for pair in pair_pool[seq * 8:(seq + 1) * 8]],
            },
        })
    if air or ground or air_photos or ground_photos:
        raise RuntimeError("还有素材没装进批次")
    return batches


def validate(scene_specs: List[Dict[str, Any]]) -> None:
    import real_shot_dedup
    import real_shot_promo_engine as engine

    deals = lihuaxi_deals.build_specs()
    conflicts = real_shot_dedup.check_specs(deals + scene_specs, {"records": [], "materials": []})
    if conflicts:
        raise RuntimeError("文案防重没过：" + "；".join(item["message"] for item in conflicts[:8]))
    issues = engine._ai_fact_issues(scene_specs, YLH)
    if issues:
        raise RuntimeError("档案校验没过：" + "；".join(issues[:8]))


def install() -> Dict[str, Any]:
    """把 94 条混剪写进批次清单，并按清单做硬链接。成交四批不动。"""
    paths = resource_batches._paths(YLH)
    manifest = resource_batches.load_manifest(YLH)
    if not manifest:
        raise RuntimeError("还没有成交四批的清单")
    deals = [batch for batch in manifest["batches"] if batch.get("deal_index") is not None]
    if [batch["id"] for batch in deals] != ["batch_01", "batch_02", "batch_03", "batch_04"]:
        raise RuntimeError("成交四批不在清单前部，停止改写")
    reserved = {item["name"] for batch in deals for item in batch["items"]}
    scene = _new_batches(paths["media"], reserved)
    pool = _topic_pool()
    specs = [build_spec(batch["no"], batch["scene_pack"], _tags_for(batch["scene_pack"]["index"], pool)) for batch in scene]
    validate(specs)
    backup = paths["manifest"].with_name("batches.json.bak-before-scene-packs")
    if not backup.exists():
        backup.write_text(paths["manifest"].read_text(encoding="utf-8"), encoding="utf-8")
    updated = dict(manifest)
    updated["themes_source"] = "curated_deals_plus_scene_packs"
    updated["updated_at"] = datetime.now().isoformat(timespec="seconds")
    updated["batches"] = deals + scene
    with resource_batches._FileLock(paths["manifest"]):
        resource_batches._write_manifest(paths["manifest"], updated)
        stats = resource_batches._materialize(paths, updated["batches"], dry_run=False)
    return {"batches": len(scene), "materialize": stats}
