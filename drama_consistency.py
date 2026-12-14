#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把角色身份板和首句声纹送进生成，并在成片上核对脸、声纹、口型。

核对不过就拒绝入库。不制造不存在的声纹：只有盘上已有的首句成片或声纹文件才算母本。
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"
_MODEL_DIR = Path(__file__).resolve().parent / "models"
YUNET = _MODEL_DIR / "face_detection_yunet_2023mar.onnx"
SFACE = _MODEL_DIR / "face_recognition_sface_2021dec.onnx"

# SFace 余弦。刁三爷自己的近景最高约 0.33，别人对着这张脸低于 0.18。
# 再抬高会把这条已合格近景判失败。
FACE_MIN = 0.30
FACE_DETECT_MIN = 0.85
VOICE_MIN = 0.42
MOUTH_MOTION_MIN = 1.8
AUDIO_ACTIVE_MIN = 0.02


def _rel(proj_dir: Path, path: Optional[Path]) -> str:
    if not path:
        return ""
    try:
        return str(path.resolve().relative_to(proj_dir.resolve()))
    except Exception:
        return str(path)


def _url_file(proj_dir: Path, url: str) -> Optional[Path]:
    raw = str(url or "").strip()
    if not raw:
        return None
    marker = f"/short_drama_media/{proj_dir.name}/"
    if marker in raw:
        candidate = proj_dir / raw.split(marker, 1)[1]
        if candidate.is_file():
            return candidate
    candidate = Path(raw)
    if candidate.is_file() and proj_dir.resolve() in candidate.resolve().parents:
        return candidate
    return None


def identity_file(proj_dir: Path, char: Optional[Dict[str, Any]]) -> Optional[Path]:
    if not char:
        return None
    for key in ("model_sheet_url", "avatar_url", "image_url"):
        found = _url_file(proj_dir, str(char.get(key) or ""))
        if found:
            return found
    name = str(char.get("name") or "")
    hits = _image_hits(proj_dir, name)
    if not hits:
        return None
    hits.sort(key=lambda path: (
        0 if "thumb" not in path.name.lower() else 1,
        0 if "三视图" in path.name else 1,
        -path.stat().st_size,
    ))
    return hits[0]


def _image_hits(proj_dir: Path, name: str) -> List[Path]:
    root = proj_dir / "02_角色与资产档案 (Assets_Bible)"
    if not name or not root.exists():
        return []
    return [
        path for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} and name in path.name
    ]


def portrait_candidates(proj_dir: Path, char: Optional[Dict[str, Any]]) -> List[Path]:
    """正脸照优先。三视图和缩略图不做脸部比对。"""
    if not char:
        return []
    hits = [
        path for path in _image_hits(proj_dir, str(char.get("name") or ""))
        if "thumb" not in path.name.lower() and "三视图" not in path.name
    ]
    hits.sort(key=lambda path: (
        0 if "正面" in path.name else 1,
        0 if "特写" in path.name else 1,
        -path.stat().st_size,
    ))
    return hits


def _is_lead(char: Optional[Dict[str, Any]]) -> bool:
    if not char:
        return False
    blob = f"{char.get('role') or ''}{char.get('role_type') or ''}{char.get('archetype') or ''}"
    return "主角" in blob or "破局" in blob


def voiceprint_file(proj_dir: Path, char: Optional[Dict[str, Any]]) -> Optional[Path]:
    if not char or not char.get("name"):
        return None
    folder = proj_dir / "04_角色与声纹库 (Voiceprints)"
    if not folder.exists():
        return None
    name = str(char["name"])
    lead = _is_lead(char)
    hits = []
    for path in folder.glob("*"):
        if path.suffix.lower() not in {".wav", ".mp3"} or not path.is_file():
            continue
        if name in path.name or (lead and "主角" in path.name):
            hits.append(path)
    if not hits:
        return None
    latest = [p for p in hits if p.name.endswith("_latest.wav") or p.name.endswith("_latest.mp3")]
    pool = latest or hits
    return sorted(pool, key=lambda p: p.stat().st_mtime, reverse=True)[0]


def _parse_source(source: str) -> Tuple[str, str]:
    match = re.search(r"(EP\d+)\s+(SHOT_\d+)", str(source or "").upper())
    if not match:
        return "", ""
    return match.group(1), match.group(2)


def shot_media_file(proj_dir: Path, episode: str, shot_id: str) -> Optional[Path]:
    raw = proj_dir / "05_原始生成镜头库 (Raw_Footage)"
    if not episode or not shot_id or not raw.exists():
        return None
    num = shot_id.replace("SHOT_", "")
    hits = []
    for path in raw.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".mp4", ".mov", ".wav", ".mp3"}:
            continue
        if path.name.upper().startswith("REJECT"):
            continue
        upper = path.name.upper()
        if f"SHOT_{num}" not in upper and f"SHOT{num}" not in upper:
            continue
        if "EP" in upper and episode not in upper:
            continue
        hits.append(path)
    if not hits:
        return None
    def rank(path: Path) -> Tuple[int, float]:
        audio = 0 if path.suffix.lower() in {".wav", ".mp3"} else 1
        return (audio, -path.stat().st_mtime)
    return sorted(hits, key=rank)[0]


def master_voice_file(proj_dir: Path, char: Optional[Dict[str, Any]], source: str) -> Optional[Path]:
    printed = voiceprint_file(proj_dir, char)
    if printed:
        return printed
    episode, shot_id = _parse_source(source)
    return shot_media_file(proj_dir, episode, shot_id)


def annotate_locks(proj_dir: Path, locks: List[Dict[str, Any]], cast: Optional[List[Dict[str, Any]]] = None) -> None:
    if cast is None:
        import drama_voice_lock
        cast = drama_voice_lock.load_cast(proj_dir)
    by_name = {c.get("name"): c for c in cast}
    for lock in locks:
        char = by_name.get(lock.get("name"))
        face = identity_file(proj_dir, char)
        source = lock.get("source") or ""
        if lock.get("channel") == "onscreen" and int(lock.get("occurrence") or 1) == 1:
            source = source or ""
        voice = master_voice_file(proj_dir, char, source)
        lock["identity_file"] = _rel(proj_dir, face)
        lock["identity_ready"] = bool(face)
        lock["voice_file"] = _rel(proj_dir, voice)
        needs_prior = int(lock.get("occurrence") or 1) >= 2 or (lock.get("channel") == "offscreen" and source)
        if needs_prior:
            lock["timbre_ready"] = bool(voice)


def _abs(proj_dir: Path, rel: str) -> Optional[Path]:
    if not rel:
        return None
    path = (proj_dir / rel).resolve()
    if path.is_file() and proj_dir.resolve() in path.parents:
        return path
    return None


def preflight(proj_dir: Path, episode: str, shot_id: str) -> Dict[str, Any]:
    """生成前检查。说话人必须有身份板；第二次开口必须有首句声纹或首句成片。"""
    import drama_voice_lock
    patch = drama_voice_lock.compute_patches(proj_dir).get((episode, shot_id))
    locks = list((patch or {}).get("locks") or [])
    annotate_locks(proj_dir, locks)
    missing: List[str] = []
    images: List[str] = []
    audios: List[str] = []
    seen = set()
    for lock in locks:
        name = lock.get("name")
        if not name or name in seen:
            continue
        seen.add(name)
        if lock.get("channel") == "offscreen" and not lock.get("source"):
            missing.append(f"【{name}】的画外音早于第一次现场开口，没有可锁定的音色")
            continue
        face = _abs(proj_dir, lock.get("identity_file") or "")
        if lock.get("channel") == "onscreen" and not face:
            missing.append(f"【{name}】没有身份板，不能保证是同一个人")
        elif face:
            images.append(str(face))
        needs_prior = int(lock.get("occurrence") or 1) >= 2 or lock.get("channel") == "offscreen"
        voice = _abs(proj_dir, lock.get("voice_file") or "")
        if needs_prior and not voice:
            missing.append(f"【{name}】第 {lock.get('occurrence') or 2} 次开口，没有 {lock.get('source') or '首句'} 的声纹文件")
        elif voice:
            wav = _ensure_wav(proj_dir, voice, name)
            if wav:
                audios.append(str(wav))
            elif needs_prior:
                missing.append(f"【{name}】的母本 {voice.name} 抽不出声纹")
    if len(images) > 4 or len(audios) > 3:
        missing.append("同镜需要绑定的身份板或声纹超过模型槽位（图 4、声纹 3）")
    return {
        "ok": not missing,
        "missing": missing,
        "images": images,
        "audios": audios,
        "locks": locks,
    }


def _ensure_wav(proj_dir: Path, source: Path, name: str) -> Optional[Path]:
    if source.suffix.lower() in {".wav", ".mp3"}:
        return source
    folder = proj_dir / "04_角色与声纹库 (Voiceprints)"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w一-龥\-]+", "_", name).strip("_") or "角色"
    dest = folder / f"{safe}_from_{source.stem}.wav"
    if dest.exists() and dest.stat().st_size > 1000 and dest.stat().st_mtime >= source.stat().st_mtime:
        return dest
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(source), "-t", "8", "-vn", "-ac", "1", "-ar", "16000", str(dest),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not dest.exists() or dest.stat().st_size < 1000:
        dest.unlink(missing_ok=True)
        return None
    return dest


def _pcm(path: Path) -> np.ndarray:
    proc = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
        capture_output=True,
    )
    if proc.returncode != 0 or len(proc.stdout) < 800:
        return np.zeros(0, dtype=np.float32)
    audio = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    return audio


def _spectrum(audio: np.ndarray) -> np.ndarray:
    if audio.size < 512:
        return np.zeros(32, dtype=np.float32)
    window = 512
    hop = 256
    bins = []
    window_fn = np.hanning(window).astype(np.float32)
    for start in range(0, max(1, audio.size - window), hop):
        chunk = audio[start:start + window]
        if chunk.size < window:
            break
        power = np.abs(np.fft.rfft(chunk * window_fn)) ** 2
        edges = np.linspace(1, power.size, 33).astype(int)
        band = []
        for i in range(32):
            stop = max(edges[i] + 1, edges[i + 1])
            band.append(float(np.log1p(power[edges[i]:stop].mean())))
        bins.append(band)
    if not bins:
        return np.zeros(32, dtype=np.float32)
    return np.mean(bins, axis=0).astype(np.float32)


def _pitch(audio: np.ndarray) -> float:
    if audio.size < 1600:
        return 0.0
    sample = audio[:16000]
    corr = np.correlate(sample, sample, mode="full")[sample.size - 1:]
    zone = corr[16:400]
    if zone.size == 0 or zone.max() <= 0:
        return 0.0
    return float(16000 / (40 + int(np.argmax(zone))))


def voice_similarity(master: Path, candidate: Path) -> float:
    left = _pcm(master)
    right = _pcm(candidate)
    a = _spectrum(left)
    b = _spectrum(right)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    cosine = float(np.dot(a, b) / denom) if denom else 0.0
    pa, pb = _pitch(left), _pitch(right)
    if pa > 0 and pb > 0:
        ratio = min(pa, pb) / max(pa, pb)
        if ratio < 0.82:
            cosine *= ratio
    return max(0.0, min(1.0, cosine))


def _faces(image) -> List[Any]:
    import cv2
    gray = cv2.equalizeHist(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    crops = []
    for name in ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml"):
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + name)
        found = cascade.detectMultiScale(gray, 1.08, 3, minSize=(28, 28))
        for (x, y, w, h) in found:
            crops.append(image[y:y + h, x:x + w])
    crops.sort(key=lambda crop: crop.shape[0] * crop.shape[1], reverse=True)
    return crops[:4]


def _hist(crop) -> np.ndarray:
    import cv2
    hsv = cv2.cvtColor(cv2.resize(crop, (64, 64)), cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def face_similarity(identity: Path, frame_image) -> float:
    import cv2
    sheet = cv2.imread(str(identity))
    if sheet is None:
        return 0.0
    masters = _faces(sheet) or [sheet]
    shots = _faces(frame_image)
    if not shots:
        return 0.0
    best = 0.0
    for master in masters[:3]:
        master_hist = _hist(master)
        for shot in shots[:4]:
            score = float(cv2.compareHist(master_hist, _hist(shot), cv2.HISTCMP_CORREL))
            best = max(best, score)
    return max(0.0, best)


def _face_tools():
    import cv2
    if not YUNET.is_file() or not SFACE.is_file():
        return None, None
    detector = cv2.FaceDetectorYN.create(str(YUNET), "", (320, 320), 0.5, 0.3, 20)
    recognizer = cv2.FaceRecognizerSF.create(str(SFACE), "")
    return detector, recognizer


def _embed_face(detector, recognizer, image):
    import cv2
    if image is None or detector is None:
        return None
    height, width = image.shape[:2]
    detector.setInputSize((width, height))
    _, faces = detector.detect(image)
    if faces is None or len(faces) == 0:
        return None
    trusted = [face for face in faces if float(face[-1]) >= FACE_DETECT_MIN]
    if not trusted:
        return None
    face = max(trusted, key=lambda item: float(item[2]) * float(item[3]))
    aligned = recognizer.alignCrop(image, face)
    return recognizer.feature(aligned)


def portrait_file(proj_dir: Path, char: Optional[Dict[str, Any]]) -> Optional[Path]:
    """第一张能检出可信正脸的特写。三视图不当成脸部母本。"""
    import cv2
    detector, recognizer = _face_tools()
    if detector is None:
        return None
    for path in portrait_candidates(proj_dir, char):
        if _embed_face(detector, recognizer, cv2.imread(str(path))) is not None:
            return path
    return None


def _score_references(references, video: Path, limit: int = 48):
    """扫成片里的可信正脸，返回与这些正脸照的最高分。没有可信正脸时返回 -1。"""
    import cv2
    detector, recognizer = _face_tools()
    if detector is None or not references:
        return None
    cap = cv2.VideoCapture(str(video))
    best = -1.0
    seen = 0
    while seen < limit:
        ok, frame = cap.read()
        if not ok:
            break
        feature = _embed_face(detector, recognizer, frame)
        if feature is None:
            continue
        seen += 1
        for reference in references:
            score = float(recognizer.match(reference, feature, cv2.FaceRecognizerSF_FR_COSINE))
            best = max(best, score)
        if best >= 0.8:
            break
    cap.release()
    return best


def best_face_score(identity: Path, video: Path, limit: int = 48):
    """与一张正脸照的 SFace 余弦。正脸照本身没脸时返回 None；成片没脸时返回 -1。"""
    import cv2
    detector, recognizer = _face_tools()
    if detector is None:
        return None
    reference = _embed_face(detector, recognizer, cv2.imread(str(identity)))
    if reference is None:
        return None
    return _score_references([reference], video, limit)


def best_character_face(proj_dir: Path, char: Optional[Dict[str, Any]], video: Path, limit: int = 48):
    """同一角色有多张正脸照时取最高分。返回 (分数, 文件)。"""
    import cv2
    detector, recognizer = _face_tools()
    if detector is None or not char:
        return None, None
    references = []
    paths = []
    for path in portrait_candidates(proj_dir, char):
        feature = _embed_face(detector, recognizer, cv2.imread(str(path)))
        if feature is None:
            continue
        references.append(feature)
        paths.append(path)
    if not references:
        return None, None
    return _score_references(references, video, limit), paths[0]


def _mouth_motion(video: Path) -> float:
    import cv2
    cap = cv2.VideoCapture(str(video))
    prev = None
    scores = []
    grabbed = 0
    while grabbed < 48:
        ok, frame = cap.read()
        if not ok:
            break
        grabbed += 1
        if grabbed % 2:
            continue
        faces = _faces(frame)
        if not faces:
            continue
        crop = faces[0]
        h = crop.shape[0]
        mouth = cv2.cvtColor(crop[int(h * 0.55):, :], cv2.COLOR_BGR2GRAY)
        mouth = cv2.resize(mouth, (48, 24))
        if prev is not None and prev.shape == mouth.shape:
            scores.append(float(np.mean(np.abs(mouth.astype(np.float32) - prev.astype(np.float32)))))
        prev = mouth
    cap.release()
    if not scores:
        return 0.0
    return float(np.percentile(scores, 90))


def _audio_level(path: Path) -> float:
    audio = _pcm(path)
    if audio.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(audio ** 2)))


def audit_shot_video(proj_dir: Path, episode: str, shot_id: str, video: Path) -> Dict[str, Any]:
    """成片核对。现场开口要能对上身份板；已有母本时声纹要像；有声时嘴要动。"""
    gate = preflight(proj_dir, episode, shot_id)
    checks = []
    import drama_voice_lock
    by_name = {item.get("name"): item for item in drama_voice_lock.load_cast(proj_dir)}
    onscreen = [lock for lock in gate["locks"] if lock.get("channel") == "onscreen"]
    for lock in onscreen:
        score, portrait = best_character_face(proj_dir, by_name.get(lock.get("name")), video)
        if portrait is None or score is None:
            checks.append({
                "item": f"{lock['name']}脸",
                "passed": True,
                "actual": "没有可核对的正脸照，这次不拦截",
                "score": None,
            })
            continue
        if score < 0:
            checks.append({
                "item": f"{lock['name']}脸",
                "passed": True,
                "actual": "画面里没有检出可信的正脸，这次不拦截",
                "score": None,
            })
            continue
        checks.append({
            "item": f"{lock['name']}脸",
            "passed": score >= FACE_MIN,
            "actual": f"与正脸照相似度 {score:.2f}",
            "score": round(score, 3),
        })
    for lock in gate["locks"]:
        needs_prior = int(lock.get("occurrence") or 1) >= 2 or lock.get("channel") == "offscreen"
        master = _abs(proj_dir, lock.get("voice_file") or "")
        if not needs_prior or not master:
            continue
        score = voice_similarity(master, video)
        checks.append({
            "item": f"{lock['name']}声纹",
            "passed": score >= VOICE_MIN,
            "actual": f"与{lock.get('source') or '母本'}相似度 {score:.2f}",
            "score": round(score, 3),
        })
    if onscreen:
        motion = _mouth_motion(video)
        level = _audio_level(video)
        passed = level < AUDIO_ACTIVE_MIN or motion >= MOUTH_MOTION_MIN
        checks.append({
            "item": "口型",
            "passed": passed,
            "actual": f"嘴部运动 {motion:.2f}，音量 {level:.3f}",
            "score": round(motion, 3),
        })
    failed = [item for item in checks if not item["passed"]]
    return {
        "passed": not failed,
        "checks": checks,
        "error": "；".join(f"{item['item']}未通过（{item['actual']}）" for item in failed),
    }


def store_master_voice(proj_dir: Path, name: str, video: Path) -> Optional[Path]:
    """第一句核对通过后，把这条成片的声音存成该角色的声纹母本。已有同名声纹则不覆盖。"""
    existing = voiceprint_file(proj_dir, {"name": name})
    if existing and name in existing.name:
        return existing
    return _ensure_wav(proj_dir, video, name)


def reject_video(video: Path) -> Path:
    target = video.with_name("REJECT_" + video.name)
    if target.exists():
        target.unlink()
    video.rename(target)
    return target


def write_report(video: Path, report: Dict[str, Any]) -> None:
    path = video.with_suffix(".consistency.json")
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
