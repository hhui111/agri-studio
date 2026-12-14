import pytest
import re
import sys
from pathlib import Path

# Add agri_studio to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import api_video

def test_smart_keyword_highlighting_structure():
    assert hasattr(api_video, "segment_and_identify_keywords")
    assert hasattr(api_video, "PAIN_POINT_TERMS")
    assert hasattr(api_video, "TIER1_CORE_TERMS")
    assert "隐形成本" in api_video.PAIN_POINT_TERMS
    assert "二次转包" in api_video.PAIN_POINT_TERMS
    assert "实勘档案" in api_video.TIER1_CORE_TERMS
    assert "三趟现场" in api_video.TIER2_TERMS
    assert "老粉" in api_video.TIER2_TERMS

def test_actual_sentence_highlights():
    hl = api_video
    
    # 1. 避坑与法务风险词优先高亮
    toks1 = hl.segment_and_identify_keywords("容易漏掉水电路土的隐形成本")
    highs1 = [w for w, is_k in toks1 if is_k]
    assert "隐形成本" in highs1
    
    toks2 = hl.segment_and_identify_keywords("防范二次转包隐患")
    highs2 = [w for w, is_k in toks2 if is_k]
    assert "二次转包" in highs2
    
    # 2. 中文数字量词识别
    toks3 = hl.segment_and_identify_keywords("我们在现场复盘时重点核验三项")
    highs3 = [w for w, is_k in toks3 if is_k]
    assert "三项" in highs3 or "重点核验" in highs3
    
    toks4 = hl.segment_and_identify_keywords("骨架热镀锌管壁厚须超两毫米")
    highs4 = [w for w, is_k in toks4 if is_k]
    assert "热镀锌管" in highs4
    
    # 3. 短句视觉反衬保护 (保留白字底色，绝不整句全黄)
    toks5 = hl.segment_and_identify_keywords("老粉都知道")
    highs5 = [w for w, is_k in toks5 if is_k]
    assert highs5 == ["老粉"]
    # 验证有白字留白
    assert any(not is_k for w, is_k in toks5)
    
    toks6 = hl.segment_and_identify_keywords("不盲目推荐")
    highs6 = [w for w, is_k in toks6 if is_k]
    assert "盲目推荐" in highs6 or "不盲目" in highs6
    assert any(not is_k for w, is_k in toks6)
    
    # 4. 兜底保护 (普通句子也不全白)
    toks7 = hl.segment_and_identify_keywords("核验细节公开可查")
    highs7 = [w for w, is_k in toks7 if is_k]
    assert len(highs7) >= 1
    assert "公开可查" in highs7 or "核验" in highs7
    
    print("All keyword highlighting tests passed!")

if __name__ == "__main__":
    test_smart_keyword_highlighting_structure()
    test_actual_sentence_highlights()
