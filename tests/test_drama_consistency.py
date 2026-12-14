#!/usr/bin/env python3
"""身份板、分人声纹和成片核对。不调用 Flow。"""
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import drama_consistency
import drama_voice_lock


def _tone(path: Path, freq: float):
    rate = 16000
    t = np.arange(rate, dtype=np.float32) / rate
    pcm = (0.2 * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16)
    with wave.open(str(path), "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def _portrait(path: Path, color):
    import cv2
    image = np.zeros((240, 240, 3), dtype=np.uint8)
    image[:] = color
    cv2.circle(image, (120, 100), 50, (210, 180, 150), -1)
    cv2.circle(image, (100, 90), 6, (20, 20, 20), -1)
    cv2.circle(image, (140, 90), 6, (20, 20, 20), -1)
    cv2.ellipse(image, (120, 120), (16, 8), 0, 0, 180, (40, 40, 80), -1)
    cv2.imwrite(str(path), image)


def test_two_speakers_get_two_audio_slots():
    text = "【参考】@音频1 绑定【char_01_shentuo】干音声纹参考；"
    locks = [
        {"name": "赵三", "char_id": "char_02_zhaosan", "channel": "onscreen", "occurrence": 2, "source": "EP01 SHOT_02", "line": "你是什么人？", "timbre_ready": True, "identity_file": "a/赵三.jpg", "voice_file": "b/赵三.wav"},
        {"name": "沈拓", "char_id": "char_01_shentuo", "channel": "onscreen", "occurrence": 2, "source": "EP01 SHOT_02", "line": "一个看不下去的人。", "timbre_ready": False, "identity_file": "a/沈拓.jpg", "voice_file": ""},
    ]
    patched = drama_voice_lock._patch_prompt(text, locks)
    assert "@音频1 绑定【char_02_zhaosan】" in patched
    assert "@音频2 绑定【char_01_shentuo】" in patched
    assert "身份板 赵三.jpg" in patched
    assert patched.count("【音色锁定】赵三") == 1
    again = drama_voice_lock._patch_prompt(patched, locks)
    assert again.count("@音频1") == 1
    assert again.count("【一致性条件】赵三") == 1


def test_preflight_requires_each_speakers_own_files(tmp_path):
    proj = tmp_path / "SDX"
    (proj / "02_角色与资产档案 (Assets_Bible)" / "定妆照与参考图库").mkdir(parents=True)
    (proj / "03_分镜脚本 (Storyboards)").mkdir(parents=True)
    (proj / "04_角色与声纹库 (Voiceprints)").mkdir(parents=True)
    face = proj / "02_角色与资产档案 (Assets_Bible)" / "定妆照与参考图库" / "甲.jpg"
    _portrait(face, (40, 80, 120))
    voice = proj / "04_角色与声纹库 (Voiceprints)" / "甲_latest.wav"
    _tone(voice, 180)
    cast = {
        "characters": [
            {"id": "c1", "name": "甲", "role": "主角", "model_sheet_url": f"/short_drama_media/SDX/{face.relative_to(proj)}"},
            {"id": "c2", "name": "乙", "role": "配角"},
        ]
    }
    (proj / "02_角色与资产档案 (Assets_Bible)" / "ASSETS.json").write_text(
        __import__("json").dumps(cast, ensure_ascii=False), encoding="utf-8"
    )
    board = {
        "episode": "EP01",
        "shots": [
            {"id": "SHOT_01", "dialogue": "甲：“第一句。”", "prompt_h3": "@音频1 绑定【乙】"},
            {"id": "SHOT_02", "dialogue": "甲：“第二句。”\n乙：“我也说。”", "prompt_h3": "@音频1 绑定【乙】"},
            {"id": "SHOT_03", "dialogue": "乙：“再说一句。”", "prompt_h3": "@音频1 绑定【甲】"},
        ],
    }
    (proj / "03_分镜脚本 (Storyboards)" / "STORYBOARDS.json").write_text(
        __import__("json").dumps(board, ensure_ascii=False), encoding="utf-8"
    )
    second = drama_consistency.preflight(proj, "EP01", "SHOT_02")
    assert second["ok"] is False
    assert any("乙" in item and "身份板" in item for item in second["missing"])
    assert any(path.endswith("甲_latest.wav") for path in second["audios"])
    assert any(path.endswith("甲.jpg") for path in second["images"])
    third = drama_consistency.preflight(proj, "EP01", "SHOT_03")
    assert any("乙" in item and "声纹" in item for item in third["missing"])
    same = drama_consistency.voice_similarity(voice, voice)
    other = tmp_path / "other.wav"
    _tone(other, 880)
    different = drama_consistency.voice_similarity(voice, other)
    assert same > 0.9
    assert different < same


def test_identity_file_prefers_turnaround_over_thumb(tmp_path):
    folder = tmp_path / "02_角色与资产档案 (Assets_Bible)" / "定妆照与参考图库"
    folder.mkdir(parents=True)
    thumb = folder / "CHAR_甲_正面特写_thumb256.jpg"
    sheet = folder / "CHAR_甲_三视图母盘.jpg"
    _portrait(thumb, (20, 20, 20))
    _portrait(sheet, (20, 20, 200))
    found = drama_consistency.identity_file(tmp_path, {"name": "甲"})
    assert found == sheet


def test_sface_keeps_own_closeup_and_rejects_the_other():
    root = Path("/path/to/home/Documents/产业短剧平台（Short Drama）/01_项目库 (Projects)/SD02_秋收夺网")
    own = root / "02_角色与资产档案 (Assets_Bible)/定妆照与参考图库/CHAR_刁龙_正面特写_20261010_095835.png"
    other = root / "02_角色与资产档案 (Assets_Bible)/定妆照与参考图库/CHAR_老周叔_正面特写_20261010_095842.png"
    video = root / "05_原始生成镜头库 (Raw_Footage)/03_已合格镜头/SHOT_02A_刁龙车内施压_合格.mp4"
    if not (own.exists() and other.exists() and video.exists() and drama_consistency.SFACE.is_file()):
        return
    same = drama_consistency.best_face_score(own, video)
    different = drama_consistency.best_face_score(other, video)
    assert same >= drama_consistency.FACE_MIN
    assert different < drama_consistency.FACE_MIN
    assert same > different


def test_face_same_image_scores_higher_than_blank(tmp_path):
    import cv2
    source = Path("/path/to/home/Documents/产业短剧平台（Short Drama）/01_项目库 (Projects)/SD02_秋收夺网/02_角色与资产档案 (Assets_Bible)/定妆照与参考图库/CHAR_刁龙_三视图母盘_20261010_095835.jpg")
    if not source.exists():
        return
    image = cv2.imread(str(source))
    blank = np.zeros_like(image)
    same = drama_consistency.face_similarity(source, image)
    other = drama_consistency.face_similarity(source, blank)
    assert same >= drama_consistency.FACE_MIN
    assert same > other
