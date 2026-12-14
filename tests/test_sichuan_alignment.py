"""四川话按句对齐，且工作台选中的音色不会掉进普通话。"""
import json
import wave
from pathlib import Path

import api_video
import api_voice_roles


FISH = (
    "承包鱼塘多少钱一亩，不能只听口头报价，先看三个核心条件。"
    "第一查水源与电力，水源稳定、通三相电的精养塘，租金明显高于靠天吃饭的老塘。"
    "第二去村委、乡镇农业农村局核对水域滩涂养殖证，避开禁养区。"
    "第三签合同写清清淤责任、水电分摊和退塘标准。"
    "了解真实农业信息，评论区留地区和面积。"
)

BURNED = [
    "承包鱼塘多少钱一亩",
    "不能只听口头报价",
    "先看三个核心条件",
    "第一查水源与电力",
    "水源稳定、通三相电的精养塘",
    "租金明显高于靠天吃饭的老塘",
    "第二去村委、乡镇农业农村局核对水域滩涂养殖证",
    "避开禁养区",
    "第三签合同写清清淤责任、水电分摊和退塘标准",
    "了解真实农业信息",
    "评论区留地区和面积",
]


def _tone(path, n, rate=24000):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x10" * n)


def test_fishpond_sentences_match_burned_lines():
    pieces = api_video.split_spoken_sentences(FISH)
    shown = [api_video._display_subtitle_text(p) for p in pieces]
    assert shown == BURNED
    assert all("、" not in p or "、" in shown[i] for i, p in enumerate(pieces))
    assert "水源稳定、" in pieces[4]


def test_sentence_track_vtt_matches_audio(tmp_path, monkeypatch):
    lengths = [24000, 36000, 18000]
    calls = []

    def fake_synth(text, out_path, role=None, timeout=900):
        calls.append(text)
        _tone(out_path, lengths[len(calls) - 1])
        return True

    monkeypatch.setattr(api_video.api_local_voice_engines, "synthesize_with_sovits", fake_synth)
    monkeypatch.setattr(api_video.api_local_voice_engines, "hold_sovits", lambda: None)
    monkeypatch.setattr(api_video.api_local_voice_engines, "release_sovits_hold", lambda: None)
    out = tmp_path / "tts.wav"
    ok = api_video.synthesize_sichuan_sentence_track(
        "先看水深，再看交通。评论区留面积。",
        out,
        {"id": "sichuan_real_master", "accent": "sichuan"},
        30,
    )
    assert ok
    assert calls == ["先看水深，", "再看交通。", "评论区留面积。"]
    assert not list(tmp_path.glob("*.sent*.wav"))
    with wave.open(str(out)) as wf:
        dur = wf.getnframes() / wf.getframerate()
    cues = api_video.parse_vtt_timings(out.with_suffix(".vtt"))
    assert [c["text"] for c in cues] == ["先看水深", "再看交通", "评论区留面积"]
    assert abs(cues[-1]["end"] - dur) < 0.02
    assert abs(sum(c["duration"] for c in cues) - dur) < 0.05


def test_selected_sichuan_role_uses_sentence_track(tmp_path, monkeypatch):
    seen = {}

    def fake_track(text, out_path, role, timeout):
        seen["id"] = role["id"]
        seen["text"] = text
        return True

    def _no_whisper(*args, **kwargs):
        raise AssertionError("whisper")

    monkeypatch.setattr(api_video, "synthesize_sichuan_sentence_track", fake_track)
    monkeypatch.setattr(api_video, "generate_vtt_from_audio_transcription", _no_whisper)
    ok = api_video.do_tts("承包鱼塘多少钱一亩，先看水深。", tmp_path / "s.wav", voice_role_id="sichuan_real_policy")
    assert ok
    assert seen["id"] == "sichuan_real_policy"
    assert "先看水深" in seen["text"]
    assert api_video.do_tts.last_engine == "gpt-sovits"


def test_group_selector_resolves_to_a_real_sichuan_role(tmp_path, monkeypatch):
    monkeypatch.setattr(api_video.api_voice_roles, "pick_random_voice_role", lambda target=None: "sichuan_real_agri")
    seen = {}

    def fake_track(text, out_path, role, timeout):
        seen["id"] = role["id"]
        seen["accent"] = role["accent"]
        return True

    monkeypatch.setattr(api_video, "synthesize_sichuan_sentence_track", fake_track)
    ok = api_video.do_tts("先看水深和交通。", tmp_path / "g.wav", voice_role_id="group:四川纯正方言")
    assert ok
    assert seen == {"id": "sichuan_real_agri", "accent": "sichuan"}


def test_mandarin_does_not_enter_sentence_track(tmp_path, monkeypatch):
    called = []

    def fake_track(*args, **kwargs):
        called.append("track")
        return False

    def fake_word(text, voice, rate, pitch, out_path, sub_path):
        Path(out_path).write_bytes(b"m" * 2000)
        Path(sub_path).write_text("WEBVTT\n\n1\n00:00:00.000 --> 00:00:01.000\n之前啊\n", encoding="utf-8")
        return True

    monkeypatch.setattr(api_video, "synthesize_sichuan_sentence_track", fake_track)
    monkeypatch.setattr(api_video, "make_word_vtt", fake_word)
    def _no_sovits(*args, **kwargs):
        raise AssertionError("sovits")

    monkeypatch.setattr(api_video, "_edge_circuit_open", lambda: False)
    monkeypatch.setattr(api_video.api_local_voice_engines, "synthesize_with_sovits", _no_sovits)
    ok = api_video.do_tts("之前啊这块地要核验。", tmp_path / "m.wav", voice_role_id="mandarin_male_expert")
    assert ok
    assert called == []
    role = api_voice_roles.get_voice_role("mandarin_male_expert")
    assert role["edge_voice"] == "zh-CN-YunyangNeural"
    assert role["accent"] == "mandarin"


def test_old_sichuan_audio_is_not_reusable(tmp_path):
    wav = tmp_path / "tts.wav"
    wav.write_bytes(b"x" * 2000)
    assert api_video.tts_voice_reusable(wav, "sichuan_real_spicy", True) is False
    api_video.stamp_tts_voice(wav, "sichuan_real_spicy", True)
    (tmp_path / "tts.vtt").write_text("WEBVTT\n\n1\n00:00:00.000 --> 00:00:01.000\n一句\n", encoding="utf-8")
    assert api_video.tts_voice_reusable(wav, "sichuan_real_spicy", True) is True
    assert api_video.tts_voice_reusable(wav, "sichuan_real_policy", True) is False
    bare = tmp_path / "old.wav"
    bare.write_bytes(b"x" * 2000)
    assert api_video.tts_voice_reusable(bare, "mandarin_male_expert", False) is True
    meta = json.loads(wav.with_suffix(".voice.json").read_text(encoding="utf-8"))
    assert meta["align"] == "sentence"
