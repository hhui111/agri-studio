#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""角色第二次开口必须沿用第一次现场开口的音色。

只把「现场开口」当作音色源。画外音、内心独白在现场首句出现之前不能建档。
第二次及以后的开口，若首句声纹或首句成片还不在盘上，标记为未就绪。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

OFFSCREEN_MARKS = ("画外", "内心", "旁白", "视频音", "视频中", "视频里")
SKIP_PREFIXES = ("片尾", "导流", "提示音", "系统提示", "字幕", "群杂", "众人", "茶客")

# 台词正文没有说话人、但 H3 把话安到了别人身上的两镜。签名句改回真正开口的人。
DIALOGUE_SIGNATURES = (
    ("SD02_秋收夺网", "EP01", "SHOT_06", "刁龙", "数据顶个屁！全县冷库我包圆了，你运得走吗？！"),
    ("SD03_茶山突围", "EP01", "SHOT_05", "周文柏", "小老弟，山路湿滑鲜叶返潮，你懂不懂什么叫理化变质？"),
)


def _episode_of(path: Path, data: Dict[str, Any]) -> str:
    ep = str(data.get("episode") or "").strip().upper()
    if ep.startswith("EP"):
        return ep
    if path.name.startswith("STORYBOARDS_EP"):
        return path.stem.replace("STORYBOARDS_", "").upper()
    return "EP01"


def storyboard_files(proj_dir: Path) -> List[Tuple[str, Path, Dict[str, Any]]]:
    sb_dir = proj_dir / "03_分镜脚本 (Storyboards)"
    paths = sorted(sb_dir.glob("STORYBOARDS_EP*.json"))
    if not paths:
        base = sb_dir / "STORYBOARDS.json"
        paths = [base] if base.exists() else []
    loaded = []
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        loaded.append((_episode_of(path, data), path, data))
    return loaded


def load_cast(proj_dir: Path) -> List[Dict[str, Any]]:
    assets = proj_dir / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json"
    if not assets.exists():
        return []
    try:
        data = json.loads(assets.read_text(encoding="utf-8"))
    except Exception:
        return []
    return [c for c in (data.get("characters") or []) if c.get("name")]


def _is_lead(char: Dict[str, Any]) -> bool:
    blob = f"{char.get('role') or ''}{char.get('role_type') or ''}{char.get('archetype') or ''}"
    return "主角" in blob or "破局" in blob


def _silent_dialogue(text: str) -> bool:
    raw = (text or "").strip()
    if not raw or raw in ("无", "无。", "无对白"):
        return True
    head = raw[:24]
    return (
        raw.startswith("无对白")
        or raw.startswith("无（")
        or "无现场开口" in head
        or raw.startswith("（无")
        or raw.startswith("(无")
        or raw.startswith("（人物闭嘴")
        or raw.startswith("字幕定格")
    )


def _normalize(text: str) -> str:
    return (text or "").replace("(", "（").replace(")", "）")


def _match_name(raw: str, names: List[str]) -> Optional[str]:
    raw = re.sub(r"^(左屏|右屏|视频中|视频里)", "", raw or "")
    if not raw or any(raw.startswith(p) for p in SKIP_PREFIXES):
        return None
    for name in sorted(names, key=len, reverse=True):
        if raw == name or raw.endswith(name):
            return name
    return None


def _quote_after(text: str, end: int) -> str:
    rest = text[end:]
    matched = re.match(r"\s*[“\"]([^”\"]{1,48})", rest)
    if matched:
        return matched.group(1).strip()
    line = rest.split("\n", 1)[0].strip(" “”\"")
    return line[:32]


def spoken_lines(text: str, names: List[str]) -> List[Dict[str, Any]]:
    """从带冒号的台词里取出角色库中的说话人。"""
    if _silent_dialogue(text):
        return []
    norm = _normalize(text)
    found = []
    seen = set()
    for match in re.finditer(r"([^\s：:\n]{1,20})[：:]", norm):
        raw = match.group(1)
        modifier = ""
        paren = re.search(r"（([^）]*)）\s*$", raw)
        if paren:
            modifier = paren.group(1)
            raw = raw[: paren.start()]
        name = _match_name(raw, names)
        if not name or name in seen:
            continue
        blob = match.group(1) + modifier
        offscreen = any(mark in blob for mark in OFFSCREEN_MARKS)
        seen.add(name)
        found.append({
            "name": name,
            "offscreen": offscreen,
            "line": _quote_after(norm, match.end()),
        })
    return found


def _h3_speakers(prompt_h3: str, names: List[str], name_by_id: Dict[str, str]) -> List[str]:
    speakers = []
    for token in re.findall(r"说话人 【([^】]+)】", prompt_h3 or ""):
        token = re.sub(r"^(左屏|右屏)", "", token)
        if token in name_by_id:
            name = name_by_id[token]
        else:
            name = _match_name(token, names)
        if name and name not in speakers:
            speakers.append(name)
    return speakers


def _bare_line(text: str) -> str:
    matched = re.search(r"[“\"]([^”\"]{1,48})[”\"]", text or "")
    if matched:
        return matched.group(1).strip()
    return (text or "").strip()[:32]


def repair_dialogue(project_name: str, episode: str, shot: Dict[str, Any]) -> None:
    dialogue = shot.get("dialogue") or ""
    for proj, ep, sid, speaker, signature in DIALOGUE_SIGNATURES:
        if project_name != proj or episode != ep or shot.get("id") != sid:
            continue
        if signature not in dialogue:
            continue
        if re.search(rf"{re.escape(speaker)}[^：:\n]{{0,8}}[：:]", _normalize(dialogue)):
            continue
        shot["dialogue"] = f"{speaker}：“{signature}”"


def resolve_speakers(shot: Dict[str, Any], names: List[str], name_by_id: Dict[str, str], id_by_name: Dict[str, str]) -> List[Dict[str, Any]]:
    dialogue = shot.get("dialogue") or ""
    monologue = shot.get("monologue") or ""
    uttered = spoken_lines(dialogue, names)
    if not uttered and not _silent_dialogue(dialogue):
        for name in _h3_speakers(shot.get("prompt_h3") or "", names, name_by_id):
            uttered.append({"name": name, "offscreen": False, "line": _bare_line(dialogue)})
        if not uttered:
            cids = shot.get("character_ids") or shot.get("characters") or []
            if isinstance(cids, str):
                cids = [cids]
            resolved = []
            for cid in cids:
                name = name_by_id.get(cid) or (cid if cid in id_by_name else None)
                if name and name not in resolved:
                    resolved.append(name)
            if len(resolved) == 1:
                uttered.append({"name": resolved[0], "offscreen": False, "line": _bare_line(dialogue)})
    mono_lines = spoken_lines(monologue, names)
    if not mono_lines and monologue and "提取视频模型内主角" in monologue:
        lead = next((n for n, cid in id_by_name.items() if n), None)
        # 主角由调用方补。这里只标记已有带名字的旁白。
    named = {item["name"] for item in uttered}
    for item in mono_lines:
        if item["name"] in named:
            continue
        item["offscreen"] = True
        uttered.append(item)
    return uttered


def _media_names(proj_dir: Path) -> List[str]:
    names = []
    raw = proj_dir / "05_原始生成镜头库 (Raw_Footage)"
    if not raw.exists():
        return names
    for path in raw.rglob("*"):
        if path.suffix.lower() not in {".mp4", ".mov", ".wav", ".mp3"}:
            continue
        if path.name.upper().startswith("REJECT"):
            continue
        names.append(path.name)
    return names


def _voiceprint_names(proj_dir: Path) -> List[str]:
    found = []
    if not proj_dir.exists():
        return found
    for path in proj_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".wav", ".mp3"}:
            continue
        if "声纹" in str(path.parent) or "Voiceprint" in path.name or path.name.endswith("_latest.wav"):
            found.append(path.name)
    return found


def _shot_media_ready(media_names: List[str], episode: str, shot_id: str) -> bool:
    num = shot_id.replace("SHOT_", "")
    for name in media_names:
        upper = name.upper()
        has_shot = f"SHOT_{num}" in upper or f"SHOT{num}" in upper
        if not has_shot:
            continue
        if episode in upper or "EP" not in upper:
            return True
    return False


def _print_ready(voiceprints: List[str], char: Optional[Dict[str, Any]]) -> bool:
    if not char:
        return False
    name = char.get("name") or ""
    for filename in voiceprints:
        if name and name in filename:
            return True
        if _is_lead(char) and "主角" in filename:
            return True
    return False


def _audio_speakers(locks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    speakers = []
    seen = set()
    for lock in locks:
        name = lock.get("name")
        if not name or name in seen:
            continue
        if lock.get("channel") == "offscreen" and not lock.get("source"):
            continue
        seen.add(name)
        speakers.append(lock)
    return speakers


def _bind_audio_slots(text: str, locks: List[Dict[str, Any]]) -> str:
    speakers = _audio_speakers(locks)
    if not text or not speakers:
        return text
    slots = [
        f"@音频{index} 绑定【{lock.get('char_id') or lock['name']}】"
        for index, lock in enumerate(speakers, start=1)
    ]
    existing = list(re.finditer(r"@音频\d+\s*绑定【[^】]+】", text))
    if existing:
        pieces = []
        cursor = 0
        for index, match in enumerate(existing):
            pieces.append(text[cursor:match.start()])
            pieces.append(slots[index] if index < len(slots) else match.group(0))
            cursor = match.end()
        pieces.append(text[cursor:])
        text = "".join(pieces)
        if len(slots) > len(existing):
            text = text.rstrip() + "；" + "；".join(slots[len(existing):])
    else:
        text = text.rstrip() + "\n" + "；".join(slots)
    for lock in speakers:
        bits = []
        if lock.get("identity_file"):
            bits.append(f"身份板 {Path(lock['identity_file']).name}")
        if lock.get("voice_file"):
            bits.append(f"声纹 {Path(lock['voice_file']).name}")
        if not bits:
            continue
        note = f"【一致性条件】{lock['name']}：" + "，".join(bits)
        if note not in text:
            text = text.rstrip() + "\n" + note
    return text


def _patch_prompt(prompt_h3: str, locks: List[Dict[str, Any]]) -> str:
    text = _bind_audio_slots(prompt_h3 or "", locks)
    notes = []
    for lock in locks:
        if lock.get("channel") == "offscreen" and not lock.get("source"):
            note = f"【音色锁定】{lock['name']}的画外音出现在第一次现场开口之前，没有可沿用的音色，禁止新配一条声音。"
        elif lock.get("occurrence", 1) >= 2 or (lock.get("channel") == "offscreen" and lock.get("source")):
            note = (
                f"【音色锁定】{lock['name']}第{lock.get('occurrence') or 2}次发声，"
                f"必须沿用{lock['source']}首句「{lock.get('line') or ''}」的音色，禁止新音色。"
            )
            if not lock.get("timbre_ready"):
                note += f"该首句声纹尚未落盘，生成前先从{lock['source']}提取声纹母盘。"
        else:
            continue
        if note not in text:
            notes.append(note)
    if notes:
        text = text.rstrip() + "\n" + "\n".join(notes)
    return text


def _apply_lock_fields(shot: Dict[str, Any], locks: List[Dict[str, Any]], proj_dir: Optional[Path] = None) -> None:
    if proj_dir is not None:
        import drama_consistency
        drama_consistency.annotate_locks(proj_dir, locks)
    shot["speaker_voice_locks"] = locks
    shot["prompt_h3"] = _patch_prompt(shot.get("prompt_h3") or "", locks)
    established = [lock for lock in locks if lock.get("channel") == "onscreen" and lock.get("occurrence") == 1]
    reused = [lock for lock in locks if lock.get("occurrence", 1) >= 2 or (lock.get("channel") == "offscreen" and lock.get("source"))]
    if established:
        shot["is_voice_anchor_provider"] = True
        shot["voice_anchor_character"] = established[0]["name"]
        shot["voice_anchor_line"] = established[0].get("line") or ""
        if not reused:
            shot["voice_anchor_source"] = ""
        elif len({item["source"] for item in reused}) == 1:
            shot["voice_anchor_source"] = reused[0]["source"]
    elif reused:
        shot["is_voice_anchor_provider"] = False
        shot["voice_anchor_character"] = reused[0]["name"]
        shot["voice_anchor_line"] = reused[0].get("line") or ""
        shot["voice_anchor_source"] = reused[0]["source"] if len({item["source"] for item in reused}) == 1 else ""
    elif shot.get("voice_anchor_source") == "EP01 SHOT_02":
        shot["is_voice_anchor_provider"] = False
        shot["voice_anchor_source"] = ""


def compute_patches(proj_dir: Path) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """按集数顺序计算每个镜头的音色锁。不写盘。"""
    cast = load_cast(proj_dir)
    names = [c["name"] for c in cast]
    id_by_name = {c["name"]: c.get("id") or c["name"] for c in cast}
    name_by_id = {c.get("id"): c["name"] for c in cast if c.get("id")}
    char_by_name = {c["name"]: c for c in cast}
    lead = next((c for c in cast if _is_lead(c)), cast[0] if cast else None)
    media = _media_names(proj_dir)
    voiceprints = _voiceprint_names(proj_dir)
    ledger: Dict[str, Dict[str, Any]] = {}
    patches: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for episode, _path, data in storyboard_files(proj_dir):
        for shot in data.get("shots") or []:
            if not isinstance(shot, dict) or not shot.get("id"):
                continue
            repair_dialogue(proj_dir.name, episode, shot)
            uttered = resolve_speakers(shot, names, name_by_id, id_by_name)
            if "提取视频模型内主角" in (shot.get("monologue") or ""):
                if lead and not any(item["name"] == lead["name"] for item in uttered):
                    uttered.append({
                        "name": lead["name"],
                        "offscreen": True,
                        "line": _bare_line(shot.get("monologue") or ""),
                    })
            locks = []
            for item in uttered:
                name = item["name"]
                char = char_by_name.get(name)
                char_id = id_by_name.get(name, name)
                if item["offscreen"]:
                    prior = ledger.get(name)
                    locks.append({
                        "name": name,
                        "char_id": char_id,
                        "channel": "offscreen",
                        "occurrence": prior["count"] if prior else 0,
                        "source": prior["source"] if prior else "",
                        "line": prior["line"] if prior else item.get("line") or "",
                        "timbre_ready": bool(prior and prior["timbre_ready"]),
                    })
                    continue
                prior = ledger.get(name)
                if not prior:
                    ready = _print_ready(voiceprints, char) or _shot_media_ready(media, episode, shot["id"])
                    source = f"{episode} {shot['id']}"
                    ledger[name] = {
                        "source": source,
                        "line": item.get("line") or "",
                        "count": 1,
                        "timbre_ready": ready,
                    }
                    locks.append({
                        "name": name,
                        "char_id": char_id,
                        "channel": "onscreen",
                        "occurrence": 1,
                        "source": source,
                        "line": item.get("line") or "",
                        "timbre_ready": ready,
                    })
                else:
                    prior["count"] += 1
                    locks.append({
                        "name": name,
                        "char_id": char_id,
                        "channel": "onscreen",
                        "occurrence": prior["count"],
                        "source": prior["source"],
                        "line": prior["line"],
                        "timbre_ready": prior["timbre_ready"],
                    })
            patches[(episode, shot["id"])] = {
                "locks": locks,
                "dialogue": shot.get("dialogue") or "",
            }
    return patches


def apply_to_shots(proj_dir: Path, episode: str, shots: List[Dict[str, Any]]) -> None:
    """把音色锁写进本次接口返回的分镜，不改磁盘。"""
    patches = compute_patches(proj_dir)
    for shot in shots:
        if not isinstance(shot, dict) or not shot.get("id"):
            continue
        patch = patches.get((episode, shot["id"]))
        if not patch:
            continue
        if patch.get("dialogue"):
            shot["dialogue"] = patch["dialogue"]
        _apply_lock_fields(shot, patch["locks"], proj_dir)


def persist_project(proj_dir: Path) -> Dict[str, int]:
    """把音色锁写回分镜文件。同一集只处理 STORYBOARDS_EP*.json，EP01 同步到 STORYBOARDS.json。"""
    patches = compute_patches(proj_dir)
    written = 0
    shots_touched = 0
    for episode, path, data in storyboard_files(proj_dir):
        changed = False
        for shot in data.get("shots") or []:
            patch = patches.get((episode, shot.get("id")))
            if not patch:
                continue
            before = json.dumps({
                "dialogue": shot.get("dialogue"),
                "locks": shot.get("speaker_voice_locks"),
                "src": shot.get("voice_anchor_source"),
                "h3": shot.get("prompt_h3"),
            }, ensure_ascii=False)
            if patch.get("dialogue"):
                shot["dialogue"] = patch["dialogue"]
            _apply_lock_fields(shot, patch["locks"], proj_dir)
            after = json.dumps({
                "dialogue": shot.get("dialogue"),
                "locks": shot.get("speaker_voice_locks"),
                "src": shot.get("voice_anchor_source"),
                "h3": shot.get("prompt_h3"),
            }, ensure_ascii=False)
            if before != after:
                changed = True
                shots_touched += 1
        if changed:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            written += 1
            if episode == "EP01":
                mirror = path.parent / "STORYBOARDS.json"
                if path.name != "STORYBOARDS.json":
                    mirror.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return {"files": written, "shots": shots_touched}


if __name__ == "__main__":
    root = Path("/path/to/home/Documents/产业短剧平台（Short Drama）/01_项目库 (Projects)")
    for proj in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith("_")):
        patches = compute_patches(proj)
        second = [k for k, v in patches.items() if any(lock.get("occurrence", 1) >= 2 for lock in v["locks"])]
        blocked = [
            (k, lock["name"], lock["source"])
            for k, v in patches.items()
            for lock in v["locks"]
            if lock.get("occurrence", 1) >= 2 and not lock.get("timbre_ready")
        ]
        print(f"{proj.name}: shots={len(patches)} second_or_later={len(second)} missing_timbre={len(blocked)}")
        for item in blocked[:8]:
            print("  ", item)
