"""短剧导演闸门：故事 → 首尾帧 → 提交前预审 → 成片终审，外加 Flow 点数预算。

思路来自 Eian 的分步闸门流程：错误在文字阶段拦，比在图片阶段便宜；
在图片阶段拦，比在视频阶段便宜。每一关都由独立审核员给出「通过 / 不通过」。

模型路由：
- 文字与图片：本机 cliproxy（127.0.0.1:8317）的 gemini-3.8-flash-high。
- 视频与声音：Google AI Studio 官方 gemini-3.8-flash（cliproxy 背后的 Antigravity
  账号对视频输入返回 403 TOS_VIOLATION，所以成片终审不走 cliproxy）。

审核只读不改素材。记录写入项目的 08_项目验收与交付记录/导演闸门记录.jsonl，
抽帧等过程文件放 ~/.agri_studio/cache/short-drama/。
"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

CLIPROXY_URL = "http://127.0.0.1:8317/v1/chat/completions"
CLIPROXY_KEY_FILE = Path.home() / ".cli-proxy-api" / "client-api-key.txt"
CLIPROXY_MODEL = "gemini-3.8-flash-high"
CLIPROXY_ROUTE_LABEL = "CLIProxy 本地网关 · Gemini Flash (High)"
OFFICIAL_MODEL = "gemini-2.5-flash"
OFFICIAL_ROUTE_LABEL = "AI Studio 官方直连 · Gemini 2.5 Flash"
OFFICIAL_BASE = "https://generativelanguage.googleapis.com"
HERMES_ENV = Path.home() / ".hermes" / ".env"
CACHE_DIR = Path.home() / ".agri_studio" / "cache" / "short-drama" / "director_gates"
FFPROBE = "/opt/homebrew/bin/ffprobe"
INLINE_LIMIT = 18 * 1024 * 1024

RECORD_SUBDIR = "08_项目验收与交付记录 (Audit_Handover)"
RECORD_FILE = "导演闸门记录.jsonl"
BUDGET_FILE = "导演闸门预算.json"

STAGES = {
    "story": "故事审核",
    "board": "分镜审核",
    "contrast": "构图明暗检查",
    "frames": "首尾帧审核",
    "presubmit": "提交前预审",
    "final": "成片终审",
}

_OUTPUT_RULE = """
只输出一个 JSON 对象，不要 Markdown，不要解释：
{"verdict": "通过" 或 "不通过",
 "score": 0-100 的整数,
 "hard_issues": [{"where": "位置或秒数", "issue": "问题", "fix": "具体改法"}],
 "minor_issues": [{"where": "...", "issue": "...", "fix": "..."}],
 "summary": "一句话结论"}
有任何一条硬伤就必须判「不通过」。硬伤指会让观众出戏、或让生成必然失败的问题；
小问题指不影响理解、可以后期修的问题。不要为了显得严格而编造问题。
"""

PROMPTS = {
    "story": """你是短剧项目的独立审核员，不参与创作，只负责挑错。请审核下面的故事 / 分镜脚本。
逐条检查：
1. 前 3 秒有没有能让人停下来的钩子，冲突是否在开场就出现。
2. 人物动机是否成立，反派是否体面而不脸谱化（不准凶相、恶魔笑）。
3. 每个镜头是否只有一个清楚的动作，时长和台词量是否匹配（约 3.2~3.5 字/秒）。
4. 是否回避了 AI 视频的常见弱点：快速复杂动作、手部精细操作、画面里的文字、
   大量人群、三人以上同框互动、镜面反射、液体物理、跨镜头服装道具连续性、长段对白口型。
   用到了就要给出改写成可生成镜头的办法。
5. 台词是否口语化、中文对白是否保留原文。
6. 是否有违规或敏感内容（血腥、暴力、真实品牌与人物）。
""",
    "board": """你是短剧项目的独立审核员，第一次看这份分镜表，只负责挑错，不改文件。
逐条检查：
1. 每镜换角度：全片平视正面是否超过 2 镜；其余是否用了俯拍、仰拍、背后、过肩、透过前景等不同机位。
2. 景别交替：有没有连续 3 镜以上同一景别。
3. 每镜是否写清「这一镜什么在动」（摄影机、焦点、光线、前景物、小动作至少一样）；有没有整镜什么都不动的「死画面」，或全片一直在晃。
4. 运镜有没有理由（跟随、推近、拉远或固定机位），有没有为动而动。
5. 走位是否写的是画面左右，有没有左右写反或含糊。
6. 构图：主角眼睛是否落在 38% 或 62%，有没有放正中。
7. 配色：是否有分场色表，每镜是否引用色表；色表的明暗关系能否保证转成黑白后人和背景分得开。
8. AI 难拍点：人物交叉、手拿小物件、画面文字、镜子倒影、左右不对称特征、一镜内换光、一人连做三个动作、俯拍看不到脸、配角太多、多人同一秒做同一动作。
9. 每镜是否带七段式视频提示词（画风、镜头、构图与配色、人物、逐秒、声音、约束），首帧 / 尾帧描述是否能在实取时长里用一两个自然动作连起来。
每条问题的 where 写镜号。

判定口径（必须遵守）：
- 时长：「建议生成时长」比「实取时长」长 0.5~1 秒是故意留的剪辑余量，七段式的「整段 N 秒」和逐秒按生成时长写，这本身不是问题。
  只有当关键动作或台词落在实取时长之外（剪掉后尾帧达不到），或台词字数超过实取时长约 3.5 字/秒，才算问题。
- 硬伤只给「生成必然失败、或观众必然出戏」的问题；「可能、容易」出错的风险写进小问题，附改法。
- 如果附了【上一轮审核意见】：上一轮提出、本轮已经按改法改了的地方，不要再反向要求改回去；
  上一轮没提过的老内容，除非确实必然失败，否则只列小问题。不要每轮换一套标准。
""",
    "contrast": """你是短剧项目的独立审核员，检查镜头首帧的构图和明暗。
每个镜头给你两张图：第一张是原图，第二张是转成黑白、并画了两条竖线的版本，竖线分别在画面从左往右 38% 和 62% 处。
另外给你每张图的亮度统计（0-255）。
逐条检查：
1. 黑白版里，主要人物和背景能不能一眼分开；分不开就是硬伤，fix 写清该把人物还是背景提亮或压暗。
2. 主角的眼睛或头是否落在 38% 或 62% 竖线附近，有没有放在正中间。
3. 画面最亮和最暗的地方是否在主角身上或附近，有没有抢眼的亮块把视线拉走。
4. 缩到手机大小看，主要人物是否还看得清。
5. 多张图之间的明暗、色调跳变是否过大（同一场应该接近）。
where 写镜头文件名。
""",
    "frames": """你是短剧项目的独立审核员，负责在生成视频之前检查首帧和尾帧（第一张图是首帧，第二张是尾帧，如果只有一张就只看首帧）。
逐条检查这 8 点：
1. 人物是否和角色设定一致（脸型、年龄、发型、服装、体型）。
2. 构图：主体位置、留白是否接近 38/62 分割，画幅是否符合要求。
3. 配色和光线方向是否符合分镜描述，首尾两帧是否一致。
4. 解剖：手指、五官、肢体是否正常。
5. 画面里有没有乱码文字、水印、Logo。
6. 首帧到尾帧的变化能否在规定时长内用一个自然动作完成，跨度太大必须判不通过。
7. 场景、道具在首尾两帧之间是否连续。
8. 是否符合下面这条镜头描述的情绪和信息。
""",
    "presubmit": """你是短剧项目的独立审核员，负责在提交视频生成之前审核视频提示词。你不改写，只判断能不能提交。
提示词支持两种标准工业格式（满足其一即可）：
- 格式 A（Eian 七段式）：【画风】【镜头】【构图与配色】【人物】【逐秒】【声音】【约束】
- 格式 B（Miller H3 六段式）：【素材段落 X】（X 秒）、【参考】（@图片1/@音频1 绑定）、【站位】、【画面】（含运镜/景别/角度/主体/运动/光影六要素）、【声音】（含固定音色描述原样复读，区分 说/内心独白/画外音）、【禁止】
逐条检查：
1. 段落标签是否齐全（七段式齐7段，或 H3 六段式齐6段），有没有互相矛盾。
2. 动作是否和时长匹配，每秒只写一个清楚的动作。
3. 若为七段式，开头 0.2 秒是否与首帧一致、结尾 0.3 秒是否与尾帧一致；若为 H3 六段式，【参考】是否明确绑定了 @图片1（角色身份板）、@图片2（单张空镜）及必要的 @音频1（声纹），且道具注明了真实厘米尺寸。
4. 声音写法是否严格区分三类：「某某说」（张嘴对口型）、「某某内心独白」（闭嘴不张嘴）、「某某画外音」（画面外说话）；中文对白是否保留中文原文，严禁翻译成英文。
5. 约束/禁止段是否写清禁止项（文字、水印、变形、多余人物、背景乱晃等）。
6. 有没有 AI 视频难以完成的动作（快速复杂动作、手部精细操作、人群、文字、液体等）。
7. 是否有违规词。
""",
    "final": """你是短剧项目的终审，是一个新进来的审核员，不知道创作过程，只看成片本身。请完整观看并收听这段视频。
逐条检查并给出时间点：
1. 人物前后是否一致（脸、服装、道具），有没有串脸、变形、闪烁。
2. 剪辑点前后有没有跳帧、黑帧、穿帮、动作不连贯。
3. 声音：对白是否清楚、是不是中文、口型是否对得上，背景音乐是否盖过人声，有没有爆音或突然静音。
4. 字幕（如有）是否与对白一致、有没有错别字、是否遮挡人脸。
5. 前 3 秒钩子是否成立，结尾是否有收束。
6. 画面里有没有水印、乱码文字，是否有「AI 生成内容」合规标注。
7. 画面亮度、饱和度是否在镜头之间一致。
""",
}


# ---------------------------------------------------------------- 基础

def _project_dir(project: str) -> Path:
    import api_short_drama
    return api_short_drama._get_project_dir(project)


def _record_path(proj_dir: Path) -> Path:
    d = proj_dir / RECORD_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    return d / RECORD_FILE


def _safe_project_file(proj_dir: Path, rel: str) -> Optional[Path]:
    """只接受项目目录内的文件，杜绝路径穿越。"""
    if not rel:
        return None
    p = Path(rel)
    if not p.is_absolute():
        p = proj_dir / p
    p = p.resolve()
    if not p.is_relative_to(proj_dir.resolve()) or not p.is_file():
        return None
    return p


def prompt_fingerprint(prompt: str, first_frame: str = "", last_frame: str = "") -> str:
    raw = "\n".join([prompt.strip(), Path(first_frame).name if first_frame else "", Path(last_frame).name if last_frame else ""])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _append_record(proj_dir: Path, rec: Dict[str, Any]) -> None:
    with _record_path(proj_dir).open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def read_records(proj_dir: Path, limit: int = 200) -> List[Dict[str, Any]]:
    p = proj_dir / RECORD_SUBDIR / RECORD_FILE
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out[-limit:]


def _parse_json(text: str) -> Dict[str, Any]:
    text = (text or "").strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError(f"审核模型没有返回 JSON：{text[:300]}")
    data = json.loads(m.group(0))
    hard = data.get("hard_issues") or []
    verdict = str(data.get("verdict", "")).strip()
    # 有硬伤就不能通过，模型自己说通过也不算
    passed = verdict == "通过" and not hard
    data["verdict"] = "通过" if passed else "不通过"
    data["passed"] = passed
    data.setdefault("minor_issues", [])
    data["hard_issues"] = hard
    return data


# ---------------------------------------------------------------- 模型调用

def _cliproxy_key() -> str:
    return CLIPROXY_KEY_FILE.read_text(encoding="utf-8").strip()


def _official_key() -> str:
    for line in HERMES_ENV.read_text(encoding="utf-8").splitlines():
        if line.startswith("GEMINI_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("~/.hermes/.env 里没有 GEMINI_API_KEY")


def _data_uri(path: Path) -> str:
    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def _call_cliproxy(system: str, text: str, images: List[Path]) -> str:
    content: List[Dict[str, Any]] = [{"type": "text", "text": text}]
    for img in images:
        content.append({"type": "image_url", "image_url": {"url": _data_uri(img)}})
    r = requests.post(
        CLIPROXY_URL,
        headers={"Authorization": f"Bearer {_cliproxy_key()}", "Content-Type": "application/json"},
        json={"model": CLIPROXY_MODEL, "temperature": 0.2,
              "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]},
        timeout=240,
    )
    if r.status_code != 200:
        raise RuntimeError(f"cliproxy {r.status_code}: {r.text[:300]}")
    data = r.json()
    choices = data.get("choices") if isinstance(data, dict) else None
    if not choices:
        raise RuntimeError(f"cliproxy 返回里没有结果：{r.text[:300]}")
    return choices[0]["message"]["content"] or ""


def _upload_official_file(path: Path, key: str, mime: str) -> Dict[str, Any]:
    size = path.stat().st_size
    start = requests.post(
        f"{OFFICIAL_BASE}/upload/v1beta/files?key={key}",
        headers={"X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
                 "X-Goog-Upload-Header-Content-Length": str(size),
                 "X-Goog-Upload-Header-Content-Type": mime, "Content-Type": "application/json"},
        json={"file": {"display_name": path.name}}, timeout=60,
    )
    upload_url = start.headers.get("X-Goog-Upload-URL")
    if not upload_url:
        raise RuntimeError(f"文件上传初始化失败：{start.status_code} {start.text[:200]}")
    up = requests.post(upload_url, headers={"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"},
                       data=path.read_bytes(), timeout=600)
    info = up.json().get("file", {})
    name = info.get("name")
    for _ in range(60):
        if info.get("state") == "ACTIVE":
            return info
        time.sleep(3)
        info = requests.get(f"{OFFICIAL_BASE}/v1beta/{name}?key={key}", timeout=30).json()
    raise RuntimeError("视频文件在 AI Studio 一直没有处理完")


def _call_official_video(system: str, text: str, video: Path) -> str:
    key = _official_key()
    mime = mimetypes.guess_type(str(video))[0] or "video/mp4"
    if video.stat().st_size <= INLINE_LIMIT:
        media = {"inline_data": {"mime_type": mime, "data": base64.b64encode(video.read_bytes()).decode()}}
    else:
        info = _upload_official_file(video, key, mime)
        media = {"file_data": {"mime_type": mime, "file_uri": info["uri"]}}
    r = requests.post(
        f"{OFFICIAL_BASE}/v1beta/models/{OFFICIAL_MODEL}:generateContent?key={key}",
        json={"system_instruction": {"parts": [{"text": system}]},
              "contents": [{"role": "user", "parts": [media, {"text": text}]}],
              "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}},
        timeout=600,
    )
    if r.status_code != 200:
        raise RuntimeError(f"AI Studio {r.status_code}: {r.text[:300]}")
    parts = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


def _probe(video: Path) -> Dict[str, Any]:
    try:
        out = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                              "stream=codec_type,width,height,r_frame_rate:format=duration",
                              "-of", "json", str(video)], capture_output=True, text=True, timeout=30)
        d = json.loads(out.stdout or "{}")
        streams = d.get("streams", [])
        v = next((s for s in streams if s.get("codec_type") == "video"), {})
        return {"duration": round(float(d.get("format", {}).get("duration", 0) or 0), 2),
                "width": v.get("width"), "height": v.get("height"), "fps": v.get("r_frame_rate"),
                "has_audio": any(s.get("codec_type") == "audio" for s in streams)}
    except Exception as e:
        return {"error": str(e)}


# ---------------------------------------------------------------- 审核入口

def _contrast_inputs(frames: List[Path]) -> tuple:
    """每张首帧生成「原图缩小版 + 黑白加 38%/62% 竖线版」，并算亮度统计。过程图放 cache。"""
    from PIL import Image, ImageDraw, ImageStat
    out_dir = CACHE_DIR / "contrast"
    out_dir.mkdir(parents=True, exist_ok=True)
    imgs: List[Path] = []
    stats: List[Dict[str, Any]] = []
    for f in frames:
        im = Image.open(f).convert("RGB")
        im.thumbnail((720, 1280))
        gray = im.convert("L")
        st = ImageStat.Stat(gray)
        w, h = gray.size
        # 中间三分之一（通常是人物）对四周的亮度差，粗略衡量人与背景分不分得开
        center = gray.crop((int(w * 0.3), int(h * 0.25), int(w * 0.7), int(h * 0.75)))
        c_mean = ImageStat.Stat(center).mean[0]
        stats.append({"file": f.name, "mean": round(st.mean[0], 1), "std": round(st.stddev[0], 1),
                      "center_mean": round(c_mean, 1), "center_vs_all": round(c_mean - st.mean[0], 1)})
        g = gray.convert("RGB")
        d = ImageDraw.Draw(g)
        for frac in (0.38, 0.62):
            x = int(w * frac)
            d.line([(x, 0), (x, h)], fill=(255, 40, 40), width=3)
        stem = f.stem[:60]
        p_color = out_dir / f"{stem}_color.jpg"
        p_gray = out_dir / f"{stem}_gray_guides.jpg"
        im.save(p_color, quality=88)
        g.save(p_gray, quality=88)
        imgs += [p_color, p_gray]
    return imgs, stats


def load_board(body: Dict[str, Any]) -> Dict[str, Any]:
    """读出本集分镜（含七段式提示词）和分场色表，供分镜审核与预审填表。"""
    proj_dir = _project_dir(str(body.get("project", "")))
    ep = re.sub(r"[^A-Z0-9]", "", str(body.get("episode", "EP01")).upper()) or "EP01"
    sb_dir = proj_dir / "03_分镜脚本 (Storyboards)"
    cand = [sb_dir / f"STORYBOARDS_{ep}.json"] + ([sb_dir / "STORYBOARDS.json"] if ep == "EP01" else [])
    shots: List[Dict[str, Any]] = []
    for c in cand:
        if c.exists():
            data = json.loads(c.read_text(encoding="utf-8"))
            shots = data.get("shots", []) if isinstance(data, dict) else data
            break
    palette_p = sb_dir / f"色表_{ep}.md"
    palette = palette_p.read_text(encoding="utf-8") if palette_p.exists() else ""
    parts = []
    out_shots = []
    for s in shots:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("id", ""))
        text = s.get("board_text") or "\n".join(
            x for x in [s.get("title", ""), f"时长 {s.get('sec', '')} 秒", s.get("desc", ""),
                        f"对白：{s.get('dialogue', '')}" if s.get("dialogue") else "", s.get("prompt", "")] if x)
        parts.append(f"=== {sid} ===\n{text}")
        out_shots.append({
            "id": sid,
            "title": s.get("title", ""),
            "sec": s.get("sec", ""),
            "prompt7": s.get("prompt7", ""),
            "prompt_h3": s.get("prompt_h3", ""),
            "speech_type": s.get("speech_type", "说"),
            "ref_bindings": s.get("ref_bindings", []),
            "lighting_lock": s.get("lighting_lock", ""),
            "has_board_text": bool(s.get("board_text")),
        })
    board = ((palette + "\n\n") if palette else "（本集还没有分场色表）\n\n") + "\n\n".join(parts)
    return {"success": True, "episode": ep, "shots": out_shots, "board": board,
            "has_palette": bool(palette), "palette_file": str(palette_p.relative_to(proj_dir)) if palette else ""}


# ---------------------------------------------------------------- 四线程导演架构 (监督员 + 代理 + 错题经验库闭环)

PITFALLS_BANK_PATH = Path.home() / "Documents" / "产业短剧平台（Short Drama）" / "05_短剧制片技能自研笔记" / "pitfalls_bank.jsonl"


def _normalize_episode(raw_ep: Any) -> str:
    s = re.sub(r"[^A-Z0-9_\-]", "", str(raw_ep or "").strip().upper())
    return s if (s and s.startswith("EP")) else "EP01"


def _record_episode(rec: Dict[str, Any]) -> str:
    return _normalize_episode(rec.get("episode") or "EP01")


def _normalize_pitfall_entry(raw: Dict[str, Any], idx: int = 0) -> Dict[str, Any]:
    """统一归一化 pitfalls_bank.jsonl 中不同历史时期的字段结构，确保前端三列与监督员检索完整非空。"""
    p = dict(raw)
    stage_code = str(p.get("stage") or "").strip()
    stage_zh = STAGES.get(stage_code, stage_code)
    pid = (
        p.get("id")
        or p.get("case_id")
        or (f"{p.get('episode', 'EP01')}_{p.get('shot_id', '')}_{stage_code}".strip("_") if p.get("shot_id") else "")
        or f"PITFALL_{idx + 1:02d}"
    )
    cat = (
        p.get("category")
        or (f"导演闸门·{stage_zh}" if stage_zh else "")
        or "短剧制作排坑"
    )
    symptom = str(p.get("symptom") or p.get("issue") or p.get("title") or p.get("topic") or "").strip()
    rule_raw = str(p.get("prevention_rule") or p.get("rule") or p.get("solution") or p.get("fix") or p.get("rule_text") or "").strip()
    # 清理 Markdown 粗体/列表符号使表格紧凑易读
    rule_clean = re.sub(r"\s+", " ", rule_raw.replace("**", "").replace("* ", "")).strip()
    if symptom and not rule_clean:
        rule_clean = str(p.get("why_it_matters") or "").strip()
    if p.get("shot_id") and p.get("shot_id") not in symptom:
        ep_prefix = f"{p.get('episode')}·" if p.get("episode") else ""
        symptom = f"[{ep_prefix}{p.get('shot_id')}] {symptom}"
    p["id"] = str(pid)
    p["category"] = str(cat)
    p["symptom"] = symptom or "历史制片风险项"
    p["prevention_rule"] = rule_clean or "严格执行分镜、声纹与物理尺寸锁死门禁"
    p.setdefault("solution", str(p.get("fix") or p["prevention_rule"]))
    return p


def load_pitfalls_bank(limit: int = 15) -> List[Dict[str, Any]]:
    """读取短剧制片错题与经验沉淀库 (pitfalls_bank.jsonl)，过滤纯套路空壳条目并统一字段契约。"""
    if not PITFALLS_BANK_PATH.exists():
        return []
    concrete: List[Dict[str, Any]] = []
    general: List[Dict[str, Any]] = []
    seen_keys = set()
    for idx, line in enumerate(PITFALLS_BANK_PATH.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            raw = json.loads(line)
        except Exception:
            continue
        norm = _normalize_pitfall_entry(raw, idx)
        # 过滤仅含「课题触发源：...真实数据溯源」的无实质内容自研头条目
        if norm["prevention_rule"].startswith("课题触发源：") or norm["prevention_rule"].startswith("真实数据溯源："):
            continue
        dedup_k = (norm["symptom"][:28], norm["prevention_rule"][:36])
        if dedup_k in seen_keys:
            continue
        seen_keys.add(dedup_k)
        if raw.get("shot_id") or raw.get("id", "").startswith("PITFALL_GATE_"):
            concrete.append(norm)
        else:
            general.append(norm)
    merged = (general + concrete)[-limit:]
    return merged


def _run_supervisor_and_proxy(
    proj_dir: Path,
    stage: str,
    shot_id: str,
    content: str,
    context: str,
    first: Optional[Path],
    last: Optional[Path],
    review_res: Dict[str, Any],
) -> Dict[str, Any]:
    """【线程3：监督员 (Supervisor)】+【线程4：代理 (Proxy)】：
    - 监督员对照辉哥铁律、Eian/Miller 制片规范与 pitfalls_bank.jsonl 历史错题，核查是否有遗漏项。
    - 代理在预算内给出自治决策（AUTO_PROCEED / HOLD_FOR_FIX / BUDGET_ALERT）。
    """
    pitfalls = load_pitfalls_bank(limit=12)
    corpus = f"{content}\n{context}"
    checklist = []
    warnings = []

    if stage in ("board", "presubmit", "story"):
        has_speech_type = any(k in corpus for k in ("说：", "说:", "说：「", "内心独白", "画外音", "人物不说话", "无对白"))
        checklist.append({"rule": "三类声音写法区分 (说/内心独白/画外音)", "ok": has_speech_type})
        if not has_speech_type:
            warnings.append("未显式标注『某某说 / 某某内心独白 / 某某画外音』，口型容易乱动")

        has_comp_rule = any(k in corpus for k in ("38%", "62%", "站位", "左", "右"))
        checklist.append({"rule": "38%/62% 黄金构图与画面左右站位", "ok": has_comp_rule})

        has_light_rule = any(k in corpus for k in ("光", "色表", "冷暖", "明暗", "#"))
        checklist.append({"rule": "同场光影四要素与分场色表锁定", "ok": has_light_rule})

    if stage == "presubmit":
        is_p7 = all(k in content for k in ("【画风】", "【镜头】", "【声音】", "【约束】"))
        is_h3 = all(k in content for k in ("【参考】", "【站位】", "【画面】", "【声音】", "【禁止】"))
        checklist.append({"rule": "七段式 (Flow) 或 H3 六段式 (@素材) 结构完整", "ok": bool(is_p7 or is_h3)})
        if is_h3 and "@图片" not in content:
            warnings.append("H3 六段式【参考】未绑定 @图片1（角色身份板）或 @图片2（场景空镜）")

    if stage == "frames":
        checklist.append({"rule": "首帧定妆与构图就绪", "ok": bool(first and first.exists())})
        if first and last:
            checklist.append({"rule": "首尾帧双图同机位叠影比对", "ok": True})

    # 匹配历史错题经验库，给出针对性防呆提醒
    matched_pitfalls = []
    for pf in pitfalls:
        cat = str(pf.get("category", ""))
        rule = str(pf.get("prevention_rule", ""))
        if stage == "presubmit" and any(k in cat for k in ("提示词", "声纹", "空间", "对白")):
            matched_pitfalls.append({"id": pf.get("id", ""), "category": cat, "rule": rule[:90]})
        elif stage == "final" and any(k in cat for k in ("字幕", "合规", "混音", "剪辑")):
            matched_pitfalls.append({"id": pf.get("id", ""), "category": cat, "rule": rule[:90]})
        elif stage in ("frames", "contrast") and any(k in cat for k in ("定妆", "构图", "道具", "空间")):
            matched_pitfalls.append({"id": pf.get("id", ""), "category": cat, "rule": rule[:90]})

    budget = get_budget(proj_dir)
    budget_ok = True
    if budget.get("credit_budget") and (budget.get("remaining") or 0) <= 0:
        budget_ok = False
        warnings.append(f"点数预算已耗尽 ({budget.get('spent')}/{budget.get('credit_budget')})")

    passed = bool(review_res.get("passed"))
    if not budget_ok:
        proxy_decision = "BUDGET_HOLD (预算耗尽·暂停出片)"
    elif passed and not warnings:
        proxy_decision = "AUTO_PROCEED (四线程全票放行·可进入下一环)"
    elif passed and warnings:
        proxy_decision = "PROCEED_WITH_NOTE (审核通过·监督员附防呆提醒)"
    else:
        proxy_decision = "HOLD_FOR_FIX (存在硬伤拦截·按改法修正后重审)"

    return {
        "supervisor_checklist": checklist,
        "supervisor_warnings": warnings,
        "pitfalls_checked": len(pitfalls),
        "matched_pitfalls": matched_pitfalls[:3],
        "proxy_decision": proxy_decision,
        "budget_remaining": budget.get("remaining"),
    }


def _auto_learn_pitfall(proj_dir: Path, new_rec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """当某镜头某环节从『不通过(有硬伤)』修正后变为『通过』时，自动把这次踩坑与改法写入 pitfalls_bank.jsonl。"""
    if not new_rec.get("passed"):
        return None
    shot_id = new_rec.get("shot_id", "")
    stage = new_rec.get("stage", "")
    history = read_records(proj_dir, limit=200)
    prev_failed = None
    for r in reversed(history):
        if r.get("shot_id") == shot_id and r.get("stage") == stage:
            if not r.get("passed") and r.get("hard_issues"):
                prev_failed = r
            break
    if not prev_failed:
        return None

    first_issue = (prev_failed.get("hard_issues") or [{}])[0]
    issue_txt = str(first_issue.get("issue", "")).strip()
    fix_txt = str(first_issue.get("fix", "")).strip()
    if not issue_txt:
        return None

    existing = load_pitfalls_bank(limit=100)
    for ex in existing:
        if issue_txt[:20] in str(ex.get("symptom", "")):
            return None

    entry = {
        "id": f"PITFALL_GATE_{datetime.now():%Y%m%d_%H%M%S}",
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "project": proj_dir.name,
        "shot_id": shot_id,
        "category": f"导演闸门·{STAGES.get(stage, stage)}自愈闭环",
        "severity": "P1-GateLearned",
        "symptom": f"[{shot_id}·{STAGES.get(stage, stage)}] 曾因硬伤被拦：{issue_txt}",
        "root_cause": f"首轮提交未满足 {STAGES.get(stage, stage)} 规范（位置：{first_issue.get('where', shot_id)}）",
        "solution": f"按独立审核员改法修正后重审通过：{fix_txt or new_rec.get('summary', '')}",
        "prevention_rule": f"后续同场镜头在【{STAGES.get(stage, stage)}】阶段必须提前自检：{fix_txt or issue_txt}",
        "status": "RESOLVED_AND_CODIFIED",
    }
    try:
        PITFALLS_BANK_PATH.parent.mkdir(parents=True, exist_ok=True)
        with PITFALLS_BANK_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry
    except Exception:
        return None


def run_review(body: Dict[str, Any]) -> Dict[str, Any]:
    stage = str(body.get("stage", "")).strip()
    if stage not in STAGES:
        return {"success": False, "error": f"未知闸门：{stage}"}
    proj_dir = _project_dir(str(body.get("project", "")))
    episode = _normalize_episode(body.get("episode"))
    shot_id = re.sub(r"[^A-Z0-9_\-]", "", str(body.get("shot_id", "")).upper()) or ("ALL" if stage in ("story", "final", "board", "contrast") else "SHOT_01")
    content = str(body.get("content") or body.get("prompt") or "").strip()
    context = str(body.get("context", "")).strip()
    aspect = str(body.get("aspect", "9:16"))
    duration = str(body.get("duration", "")).strip()
    system = PROMPTS[stage] + _OUTPUT_RULE

    first = _safe_project_file(proj_dir, str(body.get("first_frame", "")))
    last = _safe_project_file(proj_dir, str(body.get("last_frame", "")))
    video = _safe_project_file(proj_dir, str(body.get("video_path", "")))

    if stage == "presubmit":
        from drama_toolkit import sanitize_ai_video_prompt
        content, _ = sanitize_ai_video_prompt(content)

    # 注入历史错题经验库（让独立审核员与监督员共享项目记忆）
    recent_pitfalls = load_pitfalls_bank(limit=6)
    pitfall_hint = ""
    if recent_pitfalls:
        rules_str = "\n".join(f"- [{p.get('category', '')}] {p.get('prevention_rule', '')}" for p in recent_pitfalls[-4:])
        pitfall_hint = f"\n【剧组历史错题防呆经验库（请同步核查是否重犯）】\n{rules_str}\n"

    meta: Dict[str, Any] = {}
    t0 = time.time()
    try:
        if stage == "contrast":
            frames = [first, last] + [_safe_project_file(proj_dir, str(x)) for x in (body.get("extra_frames") or [])[:6]]
            frames = [f for f in frames if f]
            if not frames:
                return {"success": False, "error": "请至少选一张首帧图片"}
            imgs, stats = _contrast_inputs(frames)
            meta = {"luma": stats}
            user = f"画幅 {aspect}\n【亮度统计】\n" + json.dumps(stats, ensure_ascii=False)
            if content:
                user += f"\n【分镜 / 色表参考】\n{content}"
            raw = _call_cliproxy(system, user, imgs)
            model = CLIPROXY_MODEL
        elif stage in ("story", "presubmit", "board"):
            if not content:
                return {"success": False, "error": "没有要审核的文字"}
            user = f"画幅 {aspect}" + (f"，时长 {duration} 秒" if duration else "") + "\n"
            if context:
                user += f"【镜头 / 角色设定】\n{context}\n"
            if pitfall_hint:
                user += pitfall_hint
            if stage == "board":
                prev = next((r for r in reversed(read_records(proj_dir)) if r.get("stage") == "board"), None)
                if prev:
                    issues = [{"级别": lv, "where": i.get("where", ""), "issue": i.get("issue", ""), "fix": i.get("fix", "")}
                              for lv, key in (("硬伤", "hard_issues"), ("小问题", "minor_issues")) for i in prev.get(key, [])]
                    user += (f"【上一轮审核意见】（{prev.get('time', '')}，{prev.get('score', '')} 分；镜号可能因拆镜顺延）\n"
                             + json.dumps(issues, ensure_ascii=False) + "\n")
            user += f"【待审内容】\n{content}"
            imgs = [p for p in (first, last) if p] if stage == "presubmit" else []
            raw = _call_cliproxy(system, user, imgs)
            model = CLIPROXY_MODEL
        elif stage == "frames":
            if not first:
                return {"success": False, "error": "首帧图片不在项目目录内或不存在"}
            review_imgs = [p for p in (first, last) if p]
            if first and last:
                import drama_post
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                diff_out = CACHE_DIR / f"frame_diff_{shot_id}_{int(time.time())}.jpg"
                diff_info = drama_post.frame_diff_overlay(first, last, diff_out)
                meta["frame_diff"] = diff_info
                if diff_info.get("ok") and diff_out.exists():
                    review_imgs.append(diff_out)
            user = f"画幅 {aspect}" + (f"，时长 {duration} 秒" if duration else "")
            if meta.get("frame_diff"):
                user += f"\n【首尾帧叠影比对数据】{meta['frame_diff'].get('note', '')}"
            user += f"\n【镜头描述】\n{content or context}"
            raw = _call_cliproxy(system, user, review_imgs)
            model = CLIPROXY_MODEL
        else:
            if not video:
                return {"success": False, "error": "成片不在项目目录内或不存在"}
            meta = _probe(video)
            user = f"技术参数：{json.dumps(meta, ensure_ascii=False)}\n"
            if content or context:
                user += f"【剧本 / 分镜参考】\n{(content or '')}\n{context}"
            raw = _call_official_video(system, user, video)
            model = f"{OFFICIAL_MODEL} (AI Studio 官方)"
        result = _parse_json(raw)
    except Exception as e:
        return {"success": False, "error": f"{STAGES[stage]}调用失败：{e}"}

    sup_proxy = _run_supervisor_and_proxy(proj_dir, stage, shot_id, content, context, first, last, result)

    rec = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "episode": episode,
        "stage": stage, "stage_name": STAGES[stage], "shot_id": shot_id,
        "verdict": result["verdict"], "passed": result["passed"], "score": result.get("score"),
        "hard_issues": result["hard_issues"], "minor_issues": result["minor_issues"],
        "summary": result.get("summary", ""), "model": model, "seconds": round(time.time() - t0, 1),
        "first_frame": first.name if first else "", "last_frame": last.name if last else "",
        "video": video.name if video else "", "probe": meta,
        "supervisor": sup_proxy,
    }
    if stage == "presubmit":
        rec["prompt_fp"] = prompt_fingerprint(content, rec["first_frame"], rec["last_frame"])
        rec["prompt"] = content

    learned = _auto_learn_pitfall(proj_dir, rec)
    if learned:
        rec["learned_pitfall"] = learned

    _append_record(proj_dir, rec)
    return {"success": True, "record": rec}


def presubmit_passed(proj_dir: Path, shot_id: str, sanitized_prompt: str, first: str = "", last: str = "", episode: str = "EP01") -> bool:
    fp = prompt_fingerprint(sanitized_prompt, first, last)
    ep_norm = _normalize_episode(episode)
    for rec in reversed(read_records(proj_dir, limit=1000)):
        if _record_episode(rec) == ep_norm and rec.get("stage") == "presubmit" and rec.get("shot_id") == shot_id and rec.get("prompt_fp") == fp:
            return bool(rec.get("passed"))
    return False


def log_override(proj_dir: Path, shot_id: str, reason: str, prompt: str, episode: str = "EP01") -> None:
    _append_record(proj_dir, {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "episode": _normalize_episode(episode),
                              "stage": "override",
                              "stage_name": "导演放行", "shot_id": shot_id, "verdict": "人工放行",
                              "passed": True, "summary": reason or "未填写理由", "prompt": prompt})


# ---------------------------------------------------------------- 预算

def _budget_path(proj_dir: Path) -> Path:
    d = proj_dir / RECORD_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    return d / BUDGET_FILE


def get_budget(proj_dir: Path) -> Dict[str, Any]:
    p = _budget_path(proj_dir)
    data = {"credit_budget": 0, "spent": 0, "runs": []}
    if p.exists():
        try:
            data.update(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    data["remaining"] = (data["credit_budget"] - data["spent"]) if data["credit_budget"] else None
    return data


def set_budget(proj_dir: Path, credit_budget: int) -> Dict[str, Any]:
    data = get_budget(proj_dir)
    data["credit_budget"] = max(0, int(credit_budget))
    data.pop("remaining", None)
    _budget_path(proj_dir).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return get_budget(proj_dir)


def record_spend(proj_dir: Path, shot_id: str, credits: Optional[int], filename: str) -> None:
    data = get_budget(proj_dir)
    data.pop("remaining", None)
    data["spent"] = int(data.get("spent", 0)) + int(credits or 0)
    data.setdefault("runs", []).append({"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                        "shot_id": shot_id, "credits": credits, "file": filename})
    data["runs"] = data["runs"][-300:]
    _budget_path(proj_dir).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- 面板数据

def list_media(proj_dir: Path) -> Dict[str, List[Dict[str, Any]]]:
    images, videos, audios = [], [], []
    for sub in ("05_原始生成镜头库 (Raw_Footage)", "02_角色与资产档案 (Assets_Bible)",
                "04_角色与声纹库 (Voiceprints)", "06_配音与旁白库 (Audio_Dubbing)",
                "07_剪辑工程与成片 (Post_Production)", "07_成片母带库 (Master_Output)"):
        base = proj_dir / sub
        if not base.exists():
            continue
        for f in base.rglob("*"):
            if not f.is_file() or f.name.startswith("."):
                continue
            ext = f.suffix.lower()
            item = {"rel": str(f.relative_to(proj_dir)), "name": f.name, "mtime": f.stat().st_mtime,
                    "url": f"/short_drama_media/{proj_dir.name}/{f.relative_to(proj_dir)}"}
            if ext in (".png", ".jpg", ".jpeg", ".webp"):
                images.append(item)
            elif ext in (".mp4", ".mov", ".webm"):
                videos.append(item)
            elif ext in (".wav", ".mp3", ".m4a"):
                audios.append(item)
    images.sort(key=lambda x: -x["mtime"])
    videos.sort(key=lambda x: -x["mtime"])
    audios.sort(key=lambda x: -x["mtime"])
    return {"images": images[:200], "videos": videos[:200], "audios": audios[:100]}


def gate_overview(body: Dict[str, Any]) -> Dict[str, Any]:
    proj_dir = _project_dir(str(body.get("project", "")))
    episode = _normalize_episode(body.get("episode"))
    all_recs = read_records(proj_dir)
    ep_recs = [r for r in all_recs if _record_episode(r) == episode]

    # 检测当前集分镜最新修改时间，用于标注早于分镜重构的过期单镜闸门记录
    sb_dir = proj_dir / "03_分镜脚本 (Storyboards)"
    sb_file = sb_dir / f"STORYBOARDS_{episode}.json"
    if not sb_file.exists():
        sb_file = sb_dir / "STORYBOARDS.json"
    latest_board_time = ""
    for r in ep_recs:
        if r.get("stage") == "board" and r.get("passed") and str(r.get("time") or "") > latest_board_time:
            latest_board_time = str(r.get("time"))

    latest: Dict[str, Dict[str, Any]] = {}
    for r in ep_recs:
        item = dict(r)
        if item.get("shot_id") and item.get("shot_id") != "ALL" and latest_board_time:
            r_time = str(item.get("time") or "")
            if r_time and r_time < latest_board_time[:10]:
                item["stale"] = True
                item["stale_reason"] = f"早于分镜定稿 ({latest_board_time[:10]})，分镜改版后建议重审"
        latest[f"{item.get('shot_id')}|{item.get('stage')}"] = item

    return {
        "success": True,
        "project": proj_dir.name,
        "episode": episode,
        "records": ep_recs[-60:][::-1],
        "latest": latest,
        "budget": get_budget(proj_dir),
        "media": list_media(proj_dir),
        "pitfalls": load_pitfalls_bank(limit=10),
        "routes": {
            "text_image": CLIPROXY_ROUTE_LABEL,
            "video_audio": OFFICIAL_ROUTE_LABEL,
        },
    }


# ---------------------------------------------------------------- 人工提交包 (Flow & RunningHub MiniMax H3 双模)
# Flow 网页会把自动化浏览器判成「异常活动」，所以最后一下由人在自己的 Chrome 里点。
# H3 (RunningHub / 海螺) 支持多图 (@图片1=角色8图身份板, @图片2=单张场景空镜, @图片3=道具/站位全景) + @音频1 (声纹) 联合上传。

DOWNLOADS_DIR = Path.home() / "Downloads"
RAW_PENDING = Path("05_原始生成镜头库 (Raw_Footage)") / "02_待质检原始视频"
FLOW_URL = "https://labs.google/fx/zh/tools/flow"
RUNNINGHUB_URL = "https://www.runninghub.cn"

H3_TIERS = {
    "640p_eco": {"label": "省钱走位档 (640p · 不开超分也不二采 · 约100币/2毛)", "coins": 100},
    "1920p_pro": {"label": "主力精细档 (1920p超分 · 不开二采 · 约185币/3毛 · 推荐)", "coins": 185},
    "2pass_ultra": {"label": "特写重头戏档 (开启二采 · 约795币/1.5元)", "coins": 795},
}


def _shot_id(body: Dict[str, Any]) -> str:
    return re.sub(r"[^A-Z0-9_\-]", "", str(body.get("shot_id", "")).upper())


def _resolve_h3_assets_for_shot(proj_dir: Path, shot_id: str, episode: str = "EP01") -> List[Dict[str, Any]]:
    """根据当前镜头的登场角色、场景与道具，自动绑定 H3 所需的 @图片1~N 与 @音频1 实体文件。"""
    ep_norm = _normalize_episode(episode)
    assets_p = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
    sb_p = proj_dir / "03_分镜脚本 (Storyboards)" / f"STORYBOARDS_{ep_norm}.json"
    if not sb_p.exists():
        sb_p = proj_dir / "03_分镜脚本 (Storyboards)" / "STORYBOARDS.json"

    chars, scenes, props = [], [], []
    if assets_p.exists():
        try:
            adata = json.loads(assets_p.read_text(encoding="utf-8"))
            chars = adata.get("characters", [])
            scenes = adata.get("scenes", [])
            props = adata.get("props", [])
        except Exception:
            pass

    target_shot = {}
    if sb_p.exists():
        try:
            sdata = json.loads(sb_p.read_text(encoding="utf-8"))
            for s in sdata.get("shots", []):
                if str(s.get("id", "")).upper() == shot_id:
                    target_shot = s
                    break
        except Exception:
            pass

    bindings = []
    shot_chars = target_shot.get("character_ids") or []
    corpus = f"{target_shot.get('title', '')} {target_shot.get('desc', '')} {target_shot.get('dialogue', '')} {target_shot.get('prompt_h3', '')}"
    if not shot_chars:
        shot_chars = [c.get("name") for c in chars if c.get("name") and c.get("name") in corpus]
    if not shot_chars and chars:
        shot_chars = [chars[0].get("name")]

    img_idx = 1
    # 1. 绑定角色身份板 (@图片1, @图片2...)
    for cname in shot_chars[:2]:
        c_obj = next((c for c in chars if c.get("name") == cname), {})
        url = c_obj.get("model_sheet_url") or c_obj.get("avatar_url") or ""
        rel = url.split(f"/short_drama_media/{proj_dir.name}/", 1)[1] if f"/short_drama_media/{proj_dir.name}/" in url else ""
        bindings.append({
            "tag": f"@图片{img_idx}",
            "role": f"角色身份板：{cname}",
            "rel": rel,
            "voice_desc": c_obj.get("voice_desc", ""),
        })
        img_idx += 1

    # 2. 绑定单张场景空镜
    if scenes:
        sc = scenes[0]
        view_label = "反打空镜" if "反打" in corpus else ("站位大全景" if "全景" in corpus else "正打空镜")
        sc_url = sc.get("image_reverse_url") if "反打" in corpus else (sc.get("image_wide_url") if "全景" in corpus else sc.get("image_main_url"))
        sc_url = sc_url or sc.get("image_main_url") or ""
        sc_rel = sc_url.split(f"/short_drama_media/{proj_dir.name}/", 1)[1] if f"/short_drama_media/{proj_dir.name}/" in sc_url else ""
        bindings.append({
            "tag": f"@图片{img_idx}",
            "role": f"场景空镜（{sc.get('name', '主场景')} · {view_label}，每次只喂1张）",
            "rel": sc_rel,
        })
        img_idx += 1

    # 3. 绑定道具（若该镜提及道具）
    for p in props:
        pname = p.get("name", "")
        if pname and any(k in corpus for k in (pname[:3], "证明", "稻穗", "测试剂", "平板", "算盘", "合同")):
            p_url = p.get("image_url") or ""
            p_rel = p_url.split(f"/short_drama_media/{proj_dir.name}/", 1)[1] if f"/short_drama_media/{proj_dir.name}/" in p_url else ""
            bindings.append({
                "tag": f"@图片{img_idx}",
                "role": f"道具图：{pname}（尺寸锁：{p.get('size_cm', '已锁死标准尺寸')}）",
                "rel": p_rel,
            })
            img_idx += 1
            break

    # 4. 每个开口角色一条声纹，禁止退回成别人的 wav
    import drama_consistency
    gate = drama_consistency.preflight(proj_dir, ep_norm, shot_id)
    if gate["locks"]:
        seen = set()
        audio_i = 1
        for lock in gate["locks"]:
            name = lock.get("name")
            if not name or name in seen:
                continue
            if lock.get("channel") == "offscreen" and not lock.get("source"):
                continue
            seen.add(name)
            bindings.append({
                "tag": f"@音频{audio_i}",
                "role": f"角色纯净声纹：{name}（沿用 {lock.get('source') or '本镜首句'}）",
                "rel": lock.get("voice_file") or "",
            })
            audio_i += 1
    return bindings


def manual_pack(body: Dict[str, Any]) -> Dict[str, Any]:
    proj_dir = _project_dir(str(body.get("project", "")))
    shot_id = _shot_id(body)
    if not shot_id:
        return {"success": False, "error": "请先选择镜头"}
    from drama_toolkit import sanitize_ai_video_prompt
    prompt, _ = sanitize_ai_video_prompt(str(body.get("prompt") or body.get("content") or "").strip())
    if not prompt:
        return {"success": False, "error": "提示词为空"}
    provider_mode = str(body.get("provider_mode") or "flow").strip().lower()
    h3_tier_key = str(body.get("h3_tier") or "1920p_pro").strip()
    h3_tier = H3_TIERS.get(h3_tier_key, H3_TIERS["1920p_pro"])

    frames: Dict[str, Optional[Path]] = {}
    for key in ("first_frame", "last_frame"):
        rel = str(body.get(key, "")).strip()
        frames[key] = _safe_project_file(proj_dir, rel) if rel else None
        if rel and not frames[key]:
            return {"success": False, "error": f"{key} 不在项目目录内或不存在：{rel}"}
    first = frames["first_frame"].name if frames["first_frame"] else ""
    last = frames["last_frame"].name if frames["last_frame"] else ""
    episode = _normalize_episode(body.get("episode"))
    if not presubmit_passed(proj_dir, shot_id, prompt, first, last, episode=episode):
        return {"success": False, "gate_blocked": True,
                "error": "提交前预审未通过（或提示词 / 首尾帧改过后没重审），先跑「③ 提交前预审」。"}
    budget = get_budget(proj_dir)
    if budget["credit_budget"] and (budget["remaining"] or 0) <= 0:
        return {"success": False, "gate_blocked": True,
                "error": f"本项目点数预算已用完（{budget['spent']}/{budget['credit_budget']}）。"}
    settings = {
        "aspect": str(body.get("aspect") or "9:16"),
        "duration": str(body.get("duration") or ""),
        "model": str(body.get("model") or ("MiniMax-H3" if provider_mode == "h3_runninghub" else "")),
        "count": "x1",
        "provider_mode": provider_mode,
        "h3_tier": h3_tier["label"],
        "estimated_coins": h3_tier["coins"] if provider_mode == "h3_runninghub" else 10,
    }
    h3_bindings = _resolve_h3_assets_for_shot(proj_dir, shot_id, episode=episode)
    target_url = RUNNINGHUB_URL if provider_mode == "h3_runninghub" else FLOW_URL
    rec = {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "ts": time.time(),
           "episode": episode,
           "stage": "manual_pack", "stage_name": "人工提交包", "shot_id": shot_id,
           "verdict": "待人工生成", "passed": True,
           "summary": f"已生成 {'H3 RunningHub' if provider_mode == 'h3_runninghub' else 'Google Flow'} 提交包（{h3_tier['label'] if provider_mode == 'h3_runninghub' else settings['aspect']}）",
           "prompt_fp": prompt_fingerprint(prompt, first, last), "settings": settings,
           "first_frame": first, "last_frame": last}
    _append_record(proj_dir, rec)
    return {
        "success": True,
        "record": rec,
        "prompt": prompt,
        "flow_url": target_url,
        "runninghub_url": RUNNINGHUB_URL,
        "provider_mode": provider_mode,
        "h3_tier": h3_tier,
        "h3_bindings": h3_bindings,
        "settings": settings,
        "first_frame_rel": str(frames["first_frame"].relative_to(proj_dir)) if frames["first_frame"] else "",
        "last_frame_rel": str(frames["last_frame"].relative_to(proj_dir)) if frames["last_frame"] else "",
    }


def make_pushin_last_frame_action(body: Dict[str, Any]) -> Dict[str, Any]:
    """【首帧裁切放大生成同机位推近尾帧】：直接从选定的首帧按比例裁切 + Lanczos 放大，落盘至项目待质检目录。"""
    import drama_post
    proj_dir = _project_dir(str(body.get("project", "")))
    shot_id = _shot_id(body) or "SHOT_01"
    first = _safe_project_file(proj_dir, str(body.get("first_frame", "")))
    if not first:
        return {"success": False, "error": "请先在下拉框中选择有效的首帧图片"}
    zoom_ratio = float(body.get("zoom_ratio") or 0.80)
    dest_dir = proj_dir / RAW_PENDING
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = f"KEYFRAME_{shot_id}_PUSHIN_LAST_{datetime.now():%Y%m%d_%H%M%S}.png"
    dst = (dest_dir / name).resolve()
    res = drama_post.make_pushin_last_frame(first, dst, zoom_ratio=zoom_ratio)
    if not res.get("ok"):
        return {"success": False, "error": res.get("error", "生成推近尾帧失败")}
    rel = str(dst.relative_to(proj_dir))
    return {
        "success": True,
        "filename": name,
        "rel": rel,
        "url": f"/short_drama_media/{proj_dir.name}/{rel}",
        "note": res.get("note", ""),
    }


def frame_diff_action(body: Dict[str, Any]) -> Dict[str, Any]:
    """【首尾帧 50/50 叠影与背景漂移对比】：生成四宫格对比图并落盘至项目待质检目录供预览。"""
    import drama_post
    proj_dir = _project_dir(str(body.get("project", "")))
    shot_id = _shot_id(body) or "SHOT_01"
    first = _safe_project_file(proj_dir, str(body.get("first_frame", "")))
    last = _safe_project_file(proj_dir, str(body.get("last_frame", "")))
    if not first or not last:
        return {"success": False, "error": "请同时选择首帧和尾帧图片后再执行叠影对比"}
    dest_dir = proj_dir / RAW_PENDING
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = f"DIFF_{shot_id}_{datetime.now():%Y%m%d_%H%M%S}.jpg"
    dst = (dest_dir / name).resolve()
    res = drama_post.frame_diff_overlay(first, last, dst)
    if not res.get("ok"):
        return {"success": False, "error": res.get("error", "叠影对比失败")}
    rel = str(dst.relative_to(proj_dir))
    return {
        "success": True,
        "filename": name,
        "rel": rel,
        "url": f"/short_drama_media/{proj_dir.name}/{rel}",
        "bg_drift": res.get("bg_drift"),
        "mean_diff": res.get("mean_diff"),
        "drift_warning": res.get("drift_warning"),
        "note": res.get("note", ""),
    }


def extract_patch_frame_action(body: Dict[str, Any]) -> Dict[str, Any]:
    """【穿帮截帧补拍工具】：在穿帮发生前一刻（timestamp_sec）截取高清静帧作为补拍首帧，只重拍后半段。"""
    import drama_post
    proj_dir = _project_dir(str(body.get("project", "")))
    shot_id = _shot_id(body) or "SHOT_01"
    video = _safe_project_file(proj_dir, str(body.get("video_path", "")))
    if not video:
        return {"success": False, "error": "请先选择需要截帧补拍的视频文件"}
    t_sec = float(body.get("timestamp_sec") or 2.0)
    dest_dir = proj_dir / RAW_PENDING
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = f"KEYFRAME_{shot_id}_PATCH_AT_{str(round(t_sec, 1)).replace('.', 'p')}s_{datetime.now():%Y%m%d_%H%M%S}.png"
    dst = (dest_dir / name).resolve()
    res = drama_post.extract_patch_frame(video, t_sec, dst)
    if not res.get("ok"):
        return {"success": False, "error": res.get("error", "截帧失败")}
    rel = str(dst.relative_to(proj_dir))
    return {
        "success": True,
        "filename": name,
        "rel": rel,
        "url": f"/short_drama_media/{proj_dir.name}/{rel}",
        "timestamp_sec": res.get("timestamp_sec"),
        "remaining_sec": res.get("remaining_sec"),
        "note": res.get("note", ""),
    }


def reveal_file(body: Dict[str, Any]) -> Dict[str, Any]:
    """在访达里选中项目内的文件，方便拖进 Flow / RunningHub 的上传框。"""
    proj_dir = _project_dir(str(body.get("project", "")))
    f = _safe_project_file(proj_dir, str(body.get("rel", "")))
    if not f:
        return {"success": False, "error": "文件不在项目目录内或不存在"}
    subprocess.run(["open", "-R", str(f)], check=False, timeout=10)
    return {"success": True, "path": str(f)}


def _latest_pack(proj_dir: Path, shot_id: str, episode: str = "EP01") -> Optional[Dict[str, Any]]:
    ep_norm = _normalize_episode(episode)
    for rec in reversed(read_records(proj_dir, limit=1000)):
        if _record_episode(rec) == ep_norm and rec.get("stage") == "manual_pack" and rec.get("shot_id") == shot_id:
            return rec
    return None


def ingest_download(body: Dict[str, Any]) -> Dict[str, Any]:
    proj_dir = _project_dir(str(body.get("project", "")))
    shot_id = _shot_id(body)
    episode = _normalize_episode(body.get("episode"))
    pack = _latest_pack(proj_dir, shot_id, episode=episode) if shot_id else None
    if not pack:
        return {"success": False, "error": "这个镜头还没有人工提交包，先点「生成提交包」"}
    since = float(pack.get("ts") or 0)
    cands = []
    for f in DOWNLOADS_DIR.glob("*"):
        if f.suffix.lower() not in (".mp4", ".mov", ".webm") or f.name.startswith("."):
            continue
        st = f.stat()
        if st.st_mtime > since and st.st_size > 100_000:
            cands.append((st.st_mtime, f))
    if not cands:
        return {"success": False, "error": f"「下载」文件夹里没有 {pack['time']} 之后的新视频。出片后点下载，再点一次这里。"}
    src = max(cands)[1]
    size = src.stat().st_size
    time.sleep(1.5)
    if src.stat().st_size != size:
        return {"success": False, "error": f"{src.name} 还在下载，稍等再点"}
    dest_dir = proj_dir / RAW_PENDING
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = f"RAW_{shot_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{src.suffix.lower()}"
    dest = (dest_dir / name).resolve()
    if not dest.is_relative_to(proj_dir.resolve()):
        return {"success": False, "error": "非法目标路径"}
    import shutil
    shutil.move(str(src), str(dest))  # 移走而不是复制：一个文件只存一个正式位置
    credits = body.get("credits")
    credits = int(credits) if str(credits or "").strip().isdigit() else None
    record_spend(proj_dir, shot_id, credits, name)
    _append_record(proj_dir, {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "episode": episode,
                              "stage": "manual_ingest",
                              "stage_name": "人工生成入库", "shot_id": shot_id, "verdict": "已入库", "passed": True,
                              "summary": f"{src.name} → {name}" + (f"，记 {credits} 点" if credits is not None else "，点数未填"),
                              "video": name, "prompt_fp": pack.get("prompt_fp")})
    rel = str(dest.relative_to(proj_dir))
    out: Dict[str, Any] = {"success": True, "filename": name, "rel": rel, "from": src.name,
                           "media_url": f"/short_drama_media/{proj_dir.name}/{rel}"}
    if body.get("run_final"):
        out["final"] = run_review({"project": body.get("project"), "episode": episode, "stage": "final", "shot_id": shot_id,
                                   "video_path": rel, "content": body.get("content") or "",
                                   "context": body.get("context") or ""})
    return out


def route(action: str, body: Dict[str, Any]) -> Dict[str, Any]:
    if action == "short_drama_gate_review":
        return run_review(body)
    if action == "short_drama_gate_overview":
        return gate_overview(body)
    if action == "short_drama_gate_set_budget":
        proj_dir = _project_dir(str(body.get("project", "")))
        return {"success": True, "budget": set_budget(proj_dir, int(body.get("credit_budget") or 0))}
    if action == "short_drama_gate_manual_pack":
        return manual_pack(body)
    if action == "short_drama_gate_reveal":
        return reveal_file(body)
    if action == "short_drama_gate_ingest":
        return ingest_download(body)
    if action == "short_drama_gate_load_board":
        return load_board(body)
    if action == "short_drama_gate_pushin_last_frame":
        return make_pushin_last_frame_action(body)
    if action == "short_drama_gate_frame_diff":
        return frame_diff_action(body)
    if action == "short_drama_gate_extract_patch_frame":
        return extract_patch_frame_action(body)
    return {"success": False, "error": f"未知闸门动作：{action}"}

