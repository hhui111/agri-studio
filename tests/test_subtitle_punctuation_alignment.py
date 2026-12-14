#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import pytest
import re
from api_video import (
    align_words_to_text,
    clean_subtitle_text,
    split_text_into_clean_sentences,
    _display_subtitle_text,
    generate_proportional_vtt,
)

def test_align_words_to_text_splits_by_punctuation():
    text = "签土地流转合同只盯基础租金，调价条款漏写这一句，后期可能多掏几倍冤枉钱。排查两项红线：一是租金递增必须锁死固定周期与涨幅上限；二是写明调减机制！避免单方违约被清场？"
    
    # Simulate words from WordBoundary
    words = []
    t = 0.0
    for ch in text:
        if ch in "，。：；！？":
            t += 0.3
            continue
        words.append({
            "word": ch,
            "start": round(t, 2),
            "end": round(t + 0.2, 2)
        })
        t += 0.2
        
    segments = align_words_to_text(text, words)
    texts = [s["text"] for s in segments]
    
    # Verify every clause is split by punctuation
    assert "签土地流转合同只盯基础租金" in texts
    assert "调价条款漏写这一句" in texts
    assert "后期可能多掏几倍冤枉钱" in texts
    assert "排查两项红线" in texts
    assert "一是租金递增必须锁死固定周期与涨幅上限" in texts
    assert "二是写明调减机制" in texts
    assert "避免单方违约被清场" in texts
    
    # Verify no trailing punctuation in segment texts
    for s in segments:
        assert not re.search(r"[，。！？!?；;：:、]$", s["text"])
        assert s["end"] > s["start"]

def test_display_subtitle_text_strips_punctuation():
    assert _display_subtitle_text("严控隐性超支；") == "严控隐性超支"
    assert _display_subtitle_text("，调价条款漏写这一句，") == "调价条款漏写这一句"
    assert _display_subtitle_text("避免单方违约被清场！") == "避免单方违约被清场"
    # 截屏缺陷1：末尾句号与悬挂开书名号清洗
    assert _display_subtitle_text("下期排查设施用地备案要件。《") == "下期排查设施用地备案要件"
    # 截屏缺陷2：单边残留孤立闭书名号自愈
    assert _display_subtitle_text("流转合同防违约对赌协议范本》先收藏") == "流转合同防违约对赌协议范本先收藏"
    # 完整成对书名号保留
    assert _display_subtitle_text("《流转合同防违约对赌协议范本》先收藏") == "《流转合同防违约对赌协议范本》先收藏"
    # 孤立单边引号自愈与成对引号保留
    assert _display_subtitle_text("重点排查四项违规风险”") == "重点排查四项违规风险"
    assert _display_subtitle_text("“重点排查四项违规风险”") == "“重点排查四项违规风险”"

def test_align_words_to_text_preserves_paired_book_titles_and_separates_open_punct():
    """验证用户现场截屏中的断句案例：句末不留句号与开书名号，下一句完整保留成对书名号"""
    text = "下期排查设施用地备案要件。《流转合同防违约对赌协议范本》先收藏，找村里签合同前逐条核对保平安。"
    words_list = [
        "下期", "排查", "设施", "用地", "备案", "要件",
        "流转", "合同", "防", "违约", "对赌", "协议", "范本", "先", "收藏",
        "找", "村里", "签", "合同", "前", "逐条", "核对", "保", "平安"
    ]
    words = []
    t = 0.0
    for w in words_list:
        words.append({
            "word": w,
            "start": round(t, 2),
            "end": round(t + 0.3, 2)
        })
        t += 0.35

    segs = align_words_to_text(text, words)
    texts = [s["text"] for s in segs]

    assert texts[0] == "下期排查设施用地备案要件"
    assert texts[1] == "《流转合同防违约对赌协议范本》先收藏"
    assert texts[2] == "找村里签合同前逐条核对保平安"

def test_align_words_to_text_comma_inside_book_title_not_broken():
    """验证书名号内部包含停顿逗号时，不断裂书名"""
    text = "参考《土地管理法，实施细则》条例文本，合规使用设施用地。"
    words_list = ["参考", "土地", "管理", "法", "实施", "细则", "条例", "文本", "合规", "使用", "设施", "用地"]
    words = []
    t = 0.0
    for w in words_list:
        words.append({"word": w, "start": round(t, 2), "end": round(t + 0.2, 2)})
        t += 0.25

    segs = align_words_to_text(text, words)
    texts = [s["text"] for s in segs]

    assert texts[0] == "参考《土地管理法，实施细则》条例文本"
    assert texts[1] == "合规使用设施用地"

def test_proportional_vtt_splits_list_with_commas(tmp_path):
    vtt_path = tmp_path / "test.vtt"
    audio_path = tmp_path / "fake.wav"
    audio_path.write_bytes(b"RIFF" + b"\x00"*2000)

    script_list = [
        "谁有成片空闲土地待开发，谁要规模化投资设施大棚，先把基建预算缺口说清。",
        "进场前必须落实三项施工测算清单：一是拆解平米基建造价；二是核算管网铺设。"
    ]
    ok = generate_proportional_vtt(audio_path, script_list, vtt_path)
    assert ok
    content = vtt_path.read_text(encoding="utf-8")
    assert "谁有成片空闲土地待开发" in content
    assert "谁要规模化投资设施大棚" in content
    assert "先把基建预算缺口说清" in content
    assert "一是拆解平米基建造价" in content
    assert "二是核算管网铺设" in content

def test_split_text_into_clean_sentences_protects_brackets():
    """验证智能断句器在面对书名号、引号及标点时的保护与净化"""
    text1 = "下期排查设施用地备案要件。《流转合同防违约对赌协议范本》先收藏，找村里签合同前逐条核对保平安。"
    res1 = split_text_into_clean_sentences(text1)
    assert res1 == ["下期排查设施用地备案要件", "《流转合同防违约对赌协议范本》先收藏", "找村里签合同前逐条核对保平安"]

    text2 = "参考《土地管理法，实施细则》条例文本，合规使用设施用地。"
    res2 = split_text_into_clean_sentences(text2)
    assert res2 == ["参考《土地管理法，实施细则》条例文本", "合规使用设施用地"]
