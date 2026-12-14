"""新津梨花溪 YLHTD2026091801 的四条成交片。

每条只卖一件事，口播写死。四镜按两句一镜，对准已经看过画面的切片。
这四条各有一个核对过的批次（batch_01 到 batch_04）。选中哪一批，就只合成这一条，
镜头按该批清单顺序走。不按批次名字盲抽。
1. 整园出租：门口环线、房子和湖、坡地、园内沥青
2. 2 号十栋毛坯：湖边楼群、外立面近景，不混 6 号空地
3. 6 号 + 7 号净地：台地、窄路、空地
4. 咖啡厅、木栈道、营地，说到毛坯时切 2 号外立面
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import real_shot_dedup
import resource_batches

YLH = "YLHTD2026091801"
THEME = "lihua_deals"
# 2026-12-07 甲方周士棋（周总）指示暂缓整租、优先推 2 号及 6/7 号地块；
# 仅在周总明确放开整租后改为 True 恢复 batch_01。
ALLOW_WHOLE_PARK_RENT = False
WHOLE_PARK_RENT_HOLD_MSG = (
    "batch_01（整园出租 350万/年）已按甲方周总指示暂缓，当前优先推 2 号现房（batch_02）与 6/7 号净地（batch_03）；"
    "若周总确认放开整租，可将 lihuaxi_deals.ALLOW_WHOLE_PARK_RENT 设为 True 恢复"
)
# 这四个农田主题对这块地会写出包地、水电路。点到它们时改走四条成交片。
REDIRECTED_THEMES = {"lihua_deals", "harvest", "bargain", "risk_control", "greenhouse"}

_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".m4v"}
# 每镜一个清单，第一项是和这两句口播对得上的画面，后面是同一主体的替补。
# 文件名里的秒数是原片起点。这些切片都抽过帧看过。
_SHOTS: List[List[List[Tuple[str, str]]]] = [
    [
        [("batch_01", "IMG_4572__0.0s"), ("batch_01", "IMG_4570__0.0s")],
        [("batch_01", "DJI_0256__4.5s"), ("batch_01", "DJI_0255__0.0s")],
        [("batch_01", "IMG_4554__0.0s")],
        [("batch_01", "IMG_4486__0.0s")],
    ],
    [
        [("batch_02", "DJI_0263__0.0s")],
        [("batch_02", "IMG_4494__4.5s")],
        [("batch_02", "IMG_4556__4.5s")],
        [("batch_02", "DJI_0276__4.5s")],
    ],
    [
        [("batch_03", "IMG_4569__0.0s")],
        [("batch_03", "IMG_4549__0.0s")],
        [("batch_03", "IMG_4504__0.0s")],
        [("batch_03", "DJI_0300__0.0s")],
    ],
    [
        [("batch_04", "IMG_4545__4.5s")],
        [("batch_04", "IMG_4537__0.0s")],
        [("batch_04", "IMG_4508__0.0s"), ("batch_04", "IMG_4486__4.5s")],
        [("batch_04", "IMG_4494__0.0s")],
    ],
]

_EDITABLE = (
    "title", "copywriting", "clauses", "voice", "topic", "first_comment",
    "hook_line1", "hook_line2", "shot2_badges", "cta_badge_line1", "cta_badge_line2",
    "wx_title", "wx_copywriting", "wx_first_comment", "wx_topic",
)

_ACCOUNTS = {
    "target_account_id": "dy_yulinghui_center",
    "target_account_key": "douyin_1",
    "target_account_name": "芋灵辉·农业信息咨询中心",
    "target_wechat_account_id": "wx_yulinghui_center",
    "target_wechat_account_key": "wechat_1",
    "target_wechat_account_name": "芋灵辉.农业信息咨询中心",
    "target_accounts_desc": "🎵 芋灵辉·农业信息咨询中心 + 📺 芋灵辉.农业信息咨询中心",
}


def uses_deals(ylh_id: str, theme: str) -> bool:
    return str(ylh_id or "") == YLH and str(theme or "") in REDIRECTED_THEMES


def deal_index(theme: str) -> Optional[int]:
    """核对过的成交批次返回 0–3。别的批次返回 None。"""
    if not resource_batches.is_batch_theme(theme):
        return None
    manifest = resource_batches.load_manifest(YLH)
    if not manifest:
        return None
    for batch in manifest.get("batches") or []:
        if batch.get("id") != theme or not batch.get("curated"):
            continue
        try:
            idx = int(batch.get("deal_index"))
        except (TypeError, ValueError):
            return None
        if 0 <= idx < len(_SHOTS):
            return idx
    return None


def is_deal_batch(ylh_id: str, theme: str) -> bool:
    return str(ylh_id or "") == YLH and deal_index(theme) is not None


def is_deal_paused(theme_or_idx: Any) -> bool:
    """判断成交批次是否处于暂缓保护中（当前默认暂缓 deal_index==0 即 batch_01 整园出租）。"""
    if ALLOW_WHOLE_PARK_RENT:
        return False
    if isinstance(theme_or_idx, int) and not isinstance(theme_or_idx, bool):
        return theme_or_idx == 0
    return deal_index(str(theme_or_idx or "")) == 0


def ensure_deal_allowed(idx: int) -> None:
    if idx == 0 and not ALLOW_WHOLE_PARK_RENT:
        try:
            import real_shot_promo_engine as _engine
            err_cls = getattr(_engine, "AiSpecsError", RuntimeError)
        except Exception:
            err_cls = RuntimeError
        raise err_cls(WHOLE_PARK_RENT_HOLD_MSG)


def pack_batch(
    theme: str,
    rotate: int = 0,
    probe: Optional[Callable[..., float]] = None,
    custom: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """选中一个成交批次时，只出这一条。四镜按该批的镜头顺序锁死。"""
    idx = deal_index(theme)
    if idx is None:
        raise FileNotFoundError(f"{theme} 不是核对过的成交批次")
    ensure_deal_allowed(idx)
    probe = probe or _probe_duration
    spec = dict(build_specs()[idx])
    user = custom[0] if isinstance(custom, Sequence) and custom and isinstance(custom[0], dict) else {}
    for key in _EDITABLE:
        if user.get(key):
            spec[key] = user[key]
    used: List[Tuple[str, float, float]] = []
    picked: List[str] = []
    for options in _SHOTS[idx]:
        path = _pick_slot(options, used, probe, rotate)
        span = _span(path, probe)
        if span:
            used.append(span)
        picked.append(str(path))
    spec["_pinned_media"] = picked
    spec["theme"] = THEME
    spec["locked_copy"] = True
    return [spec]


def build_specs() -> List[Dict[str, Any]]:
    """四条口播。数字在口播里用汉字，标题和发布文案用阿拉伯数字，都照档案原样。"""
    rows = [
        _deal(
            "01", "整园出租", "sichuan_real_platform", (16, 185, 129),
            title="新津梨花溪整园出租，一年350万，景区里现成",
            copywriting="成都新津梨花溪核心区，整园出租一年350万。沥青环线通到门口，房子和湖面都在园区里，1号到4号能进旅游大巴。建设用地以外的农地不打包，要用多少自己向原出租方续租。评论区留整园，私信约看。",
            topic="#新津土地出租 #梨花溪文旅 #整园招租 #乡村度假 #芋灵辉农业",
            first_comment="【YLHTD2026091801】成都新津梨花溪，整园出租350万/年。农地不在交易里，按需自己续租。评论区留整园，或私信约看。",
            wx_title="新津梨花溪整园出租一年350万",
            wx_copywriting="成都新津，4A梨花溪核心区。整园一年350万，沥青环线通到门口，房子和湖面都在园区里。1号到4号能进旅游大巴。建设用地以外的农地不打包，要用多少向原出租方续租。想看的朋友私信约时间。",
            wx_topic="#新津文旅 #梨花溪 #乡村度假",
            wx_first_comment="编号 YLHTD2026091801。整园出租350万/年，农地按需续租。私信约看。",
            top_pill="整园出租 | 新津梨花溪 · 一年350万",
            hook_line1="整园一年350万，景区里现成",
            hook_line2="农地不打包，按需自己续租",
            shot2_badges=["房子和湖面都在", "整园一年350万", "1到4号可进大巴"],
            card_title="整园出租",
            card_rows=[("位置", "成都·新津", False), ("租金", "350万/年", True), ("进场", "1到4号可进大巴", True), ("不含", "农地按需续租", True)],
            cta1="▸ 评论区留【整园】◂",
            cta2="私信约看整园",
            clauses=[
                "梨花溪核心区，整园一年三百五十万。",
                "沥青环线通到门口，车能开进来。",
                "房子和湖面，都在这一圈园区里。",
                "一号到四号地，旅游大巴进得去。",
                "建设用地以外的农地，不在这笔交易里。",
                "要用农地，自己向原出租方续租。",
                "想约整园看地的，评论区留个整园。",
                "编号放在置顶评论，私信约看整园。",
            ],
        ),
        _deal(
            "02", "2号现房", "sichuan_real_master", (245, 158, 11),
            title="新津梨花溪2号十栋毛坯，业主净得2600万",
            copywriting="新津梨花溪2号，十栋毛坯对着湖，建筑大约3600平方米，业主净得2600万。税费和大约800万债务由买方承担。地还在抵押，过户前要先解押。评论区留2号，私信约看这十栋。",
            topic="#新津现房 #梨花溪民宿 #集体建设用地 #康养项目 #芋灵辉农业",
            first_comment="【YLHTD2026091801】2号十栋毛坯，业主净得2600万。税费和约800万债务买方承担，地在抵押，过户前先解押。评论区留2号。",
            wx_title="2号十栋毛坯对着湖，净得2600万",
            wx_copywriting="新津梨花溪2号，十栋毛坯对着湖，大约3600平方米。业主到手2600万，税费和大约800万债务由买方承担。地还在抵押，过户前要先解押。想看哪一栋，私信约。",
            wx_topic="#新津现房 #梨花溪民宿 #康养项目",
            wx_first_comment="编号 YLHTD2026091801。2号净得2600万，毛坯，债务买方承担。私信约看。",
            top_pill="2号十栋毛坯 | 正对湖面 · 水电燃气到户",
            hook_line1="十栋毛坯正对着湖",
            hook_line2="水电燃气到户，装修自己定",
            shot2_badges=["近看是毛坯框架", "下面带地下室", "水电燃气到户"],
            card_title="2号现房",
            card_rows=[("位置", "成都·新津", False), ("建筑", "十栋约3600㎡", True), ("房型", "七栋三层 · 三栋两层", True), ("现状", "毛坯框架，带地下室", True)],
            cta1="▸ 评论区留【2号】◂",
            cta2="私信约看十栋毛坯",
            clauses=[
                "梨花溪园区里，十栋毛坯房，正对着湖。",
                "建筑面积大概三千六百平，七栋三层。",
                "三栋临湖的是两层，格局各不相同。",
                "房子是毛坯框架，下面还带地下室。",
                "外墙管道燃气已经装到户，水电到栋。",
                "一号到四号这一片，旅游大巴开得进来。",
                "接手做民宿、会所、康养都合适，装修自己定。",
                "想看这十栋的，评论区留个二号。",
            ],
        ),
        _deal(
            "03", "6号7号净地", "sichuan_real_policy", (59, 130, 246),
            title="新津梨花溪6号7号红本净地，11.9亩1494万",
            copywriting="新津梨花溪6号2.2亩加7号9.7亩，红本净地合计11.9亩，组合价1494万。支路只有3.5米，大车进不去。7号是半山台地。评论区留净地，私信约看这两块。",
            topic="#新津净地 #梨花溪土地 #红本建地 #文旅用地 #芋灵辉农业",
            first_comment="【YLHTD2026091801】6号2.2亩加7号9.7亩，合计11.9亩，1494万。支路3.5米，大车进不去。评论区留净地。",
            wx_title="6号7号净地11.9亩，总价1494万",
            wx_copywriting="新津梨花溪6号2.2亩、7号9.7亩，都是红本集体建设用地净地，合计11.9亩，组合价1494万。支路只有3.5米，大车进不去。7号是半山台地。私信约看。",
            wx_topic="#新津净地 #红本建地 #文旅用地",
            wx_first_comment="编号 YLHTD2026091801。11.9亩净地1494万，支路3.5米。私信约看。",
            top_pill="6号7号净地 | 合计11.9亩 · 红本在手",
            hook_line1="11.9亩红本净地，两块",
            hook_line2="支路只有3.5米，大车进不去",
            shot2_badges=["支路只有3.5米", "大车进不去", "6号2.2亩 · 7号9.7亩"],
            card_title="6号和7号净地",
            card_rows=[("位置", "成都·新津", False), ("面积", "11.9亩", True), ("构成", "6号2.2亩 · 7号9.7亩", True), ("支路", "3.5米，大车不进", True)],
            cta1="▸ 评论区留【净地】◂",
            cta2="私信约看6号和7号",
            clauses=[
                "园区里两块红本净地，六号加七号。",
                "合计十一点九亩，都是集体建设用地。",
                "六号二点二亩，三通一平，地面已经平好。",
                "七号九点七亩，坐北朝南的半山台地。",
                "台地要按高差做设计，施工提前算好。",
                "支路有效宽度三米五，大车进不去。",
                "两块证都在手，做民宿、研学、康养都行。",
                "想看这两块的，评论区留个净地。",
            ],
        ),
        _deal(
            "04", "现成业态", "sichuan_real_platform", (5, 150, 105),
            title="梨花溪咖啡厅栈道营地都在，接手改业态",
            copywriting="梨花溪里玻璃咖啡厅、湖滨木栈道和轻奢露营都已建成。2号十栋还是毛坯，装修后才能营业。评论区留业态，私信约看咖啡厅、栈道和营地。",
            topic="#梨花溪营地 #新津文旅 #玻璃咖啡厅 #乡村会所 #芋灵辉农业",
            first_comment="【YLHTD2026091801】玻璃咖啡厅、木栈道和露营已建成。2号十栋是毛坯，装修后才能营业。评论区留业态。",
            wx_title="咖啡厅栈道营地都在，毛坯要装修",
            wx_copywriting="梨花溪的玻璃咖啡厅、湖滨木栈道和轻奢露营已经建成。2号十栋还是毛坯，要装修才能营业。想做民宿或会所的，私信约看。",
            wx_topic="#梨花溪营地 #新津文旅 #乡村会所",
            wx_first_comment="编号 YLHTD2026091801。咖啡厅、栈道、营地已建成，2号毛坯要装修。私信约看。",
            top_pill="现成业态 | 咖啡厅 · 栈道 · 营地",
            hook_line1="咖啡厅栈道营地都在",
            hook_line2="2号还是毛坯，装修才能开业",
            shot2_badges=["湖滨木栈道", "咖啡厅已建成", "露营帐篷已搭"],
            card_title="已经建成的业态",
            card_rows=[("位置", "成都·新津", False), ("现成", "咖啡厅·栈道·营地", True), ("营地", "帐篷已经搭好", True), ("2号", "毛坯，装修后营业", True)],
            cta1="▸ 评论区留【业态】◂",
            cta2="私信约看咖啡厅和栈道",
            clauses=[
                "玻璃咖啡厅，现场已经建成。",
                "咖啡厅这栋，人走到门口就看见。",
                "湖滨木栈道，沿着水面走。",
                "栈道铺在湖边，可以直接上去。",
                "湖边帐篷已经搭好，营地就在这。",
                "轻奢露营这一片，现在就能看见。",
                "二号十栋还是毛坯，装修后才能营业。",
                "评论区留个业态，私信约看现场。",
            ],
        ),
    ]
    return rows


def pin_media(specs: Sequence[Dict[str, Any]], probe: Optional[Callable[..., float]] = None, rotate: int = 0) -> List[Dict[str, Any]]:
    """按四条的镜头顺序各锁 4 段不重叠的实拍切片。rotate 用来换一批时错开起点。"""
    probe = probe or _probe_duration
    used: List[Tuple[str, float, float]] = []
    out: List[Dict[str, Any]] = []
    for spec, shots in zip(specs, _SHOTS):
        item = dict(spec)
        picked: List[str] = []
        for options in shots:
            path = _pick_slot(options, used, probe, rotate)
            span = _span(path, probe)
            if span:
                used.append(span)
            picked.append(str(path))
        item["_pinned_media"] = picked
        out.append(item)
    return out


def _deal(no, slug, voice, rgb, **text) -> Dict[str, Any]:
    spec = {
        "id": f"promo_{no}",
        "theme": THEME,
        "locked_copy": True,
        "filename": f"{YLH}_成交{no}_{slug}.mp4",
        "cover_name": f"{YLH}_成交{no}_封面.jpg",
        "matrix_doc_filename": f"{YLH}_成交{no}_{slug}.mp4",
        "voice": voice,
        "bgm": "",
        "theme_rgb": rgb,
        "accent_rgb": (254, 243, 199),
        "cta_badge_line1": text.pop("cta1"),
        "cta_badge_line2": text.pop("cta2"),
        **_ACCOUNTS,
        **text,
    }
    return spec


def _pick_slot(options: Sequence[Tuple[str, str]], used: List[Tuple[str, float, float]], probe, rotate: int) -> Path:
    """rotate 只在同一主体的替补里换，不换到别的景物。"""
    if not options:
        raise FileNotFoundError("镜头没有指定画面")
    start = rotate % len(options)
    ordered = list(options[start:]) + list(options[:start])
    for batch_id, needle in ordered:
        path = _pick_named(batch_id, needle, used, probe)
        if path is not None:
            return path
    batch_id, needle = ordered[0]
    raise FileNotFoundError(f"{batch_id} 的 {needle} 没有不重叠的切片")


def _pick_named(batch_id: str, needle: str, used: List[Tuple[str, float, float]], probe) -> Optional[Path]:
    paths = [Path(p) for p in resource_batches.batch_media_paths(YLH, batch_id)]
    pool = [
        p for p in paths
        if p.suffix.lower() in _VIDEO_EXTS and needle in p.name and real_shot_dedup.SLICE_RE.match(p.name)
    ]
    for path in sorted(pool, key=lambda p: p.name):
        span = _span(path, probe)
        if span and any(real_shot_dedup._overlaps(span, other) for other in used):
            continue
        return path
    return None


def _span(path: Path, probe) -> Optional[Tuple[str, float, float]]:
    try:
        duration = float(probe(path) or 0)
    except Exception:
        duration = 4.5
    if duration <= 0:
        duration = 4.5
    return real_shot_dedup.source_span(path.name, duration)


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    ).strip()
    return float(out)
