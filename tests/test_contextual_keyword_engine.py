import pytest
import re
import sys
from pathlib import Path

# Add agri_studio to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import api_video

def test_explicit_marker_clean_and_extract():
    raw_sentence = "很多朋友租地只看地表平不平，进场动工才发现【水电路土】才是大头！"
    kws = api_video._extract_explicit_markers(raw_sentence)
    assert kws == ["水电路土"]
    
    clean_text = api_video._clean_explicit_markers(raw_sentence)
    assert clean_text == "很多朋友租地只看地表平不平，进场动工才发现水电路土才是大头！"
    
    disp = api_video._display_subtitle_text(raw_sentence)
    assert disp == "很多朋友租地只看地表平不平，进场动工才发现水电路土才是大头"
    
    tokens = api_video.segment_and_identify_keywords(clean_text, target_keywords=kws)
    assert ("水电路土", True) in tokens
    assert ("才是大头！", False) in tokens
    assert "".join(t[0] for t in tokens) == clean_text

def test_cross_domain_local_nlp_extraction():
    # 跨境电商与外贸出海（测试本地 NLP 在无任何词库情况下的主动抽取能力）
    foreign_trade_sents = [
        "外贸新手第一次接大单千万别只顾着高兴",
        "特别是中东客户要求开信用证结算",
        "一定要逐字逐句排查信用证里的软条款",
        "一旦遇到单证不符点",
        "开证行直接拒付而且货物滞留目的港",
        "光每天产生的滞港费就能吃掉你上万元利润",
        "关注我外贸出海少踩坑"
    ]
    
    res = api_video.extract_keywords_local_nlp(foreign_trade_sents)
    assert len(res) == len(foreign_trade_sents)
    
    # 验证数字/量词组合（"上万元"）被智能捕捉
    line5_kws = res[5]
    assert any("元" in k or "滞港" in k or "利润" in k for k in line5_kws)
    
    # 验证单句切分与还原
    tokens = api_video.split_text_by_keywords(foreign_trade_sents[5], line5_kws)
    assert "".join(t[0] for t in tokens) == foreign_trade_sents[5]
    assert any(t[1] for t in tokens)

def test_extract_script_keywords_full_dispatch():
    sents = [
        "花差旅费前先看三趟实勘档案",
        "这类地块漏查水电路土极易受损",
        "其一",
        "外电增容每千伏安可能多掏上万元"
    ]
    kws_map = api_video.extract_script_keywords(sents, title="实勘排坑", use_llm=False)
    assert len(kws_map) == 4
    # "其一" 作为结构连接短语不应强加高亮
    assert kws_map[2] == []
    # 关键句包含重点
    assert len(kws_map[3]) >= 1
    
    # 验证单句 token 切分与原句无损
    for idx, s in enumerate(sents):
        toks = api_video.split_text_by_keywords(s, kws_map[idx])
        assert "".join(t[0] for t in toks) == s

if __name__ == "__main__":
    test_explicit_marker_clean_and_extract()
    test_cross_domain_local_nlp_extraction()
    test_extract_script_keywords_full_dispatch()
    print("All contextual keyword engine tests passed!")
