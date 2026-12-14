import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import polyphone_defense
import api_video
import api_daily_ops
from audit.qa import check_content_quality


def test_full_character_scan():
    # 1. 测试全量字符级多音字扫描（只要涉及多音字就全量检出）
    text = "这片流转地别只看租金，会计把账算明白，养殖圈舍要定期消杀，种地要讲科学，农作物长势喜人。"
    all_polys = polyphone_defense.scan_all_polyphones(text)
    
    print(f"Total polyphonic characters detected: {len(all_polys)}")
    assert len(all_polys) >= 10
    chars = [p["char"] for p in all_polys]
    assert "地" in chars
    assert "圈" in chars
    assert "种" in chars
    assert "长" in chars
    assert "会" in chars
    print("✅ test_full_character_scan passed!")


def test_multi_category_risk_detection():
    # 2. 测试跨领域多类别多音字语意检测
    sample_text = (
        "流转地别只看租金。"
        "签合同前得先核算。"
        "猪圈和羊圈要定期通风。"
        "农资供给要保障。"
        "村里分田到户要公平。"
        "种地要看土壤条件。"
        "涉农产品价差很明显。"
        "专业出纳会计核算成本。"
    )
    risks = polyphone_defense.detect_polyphone_risks(sample_text)
    print(f"Total risk instances detected: {len(risks)}")
    assert len(risks) >= 7
    
    rule_ids = {r["rule_id"] for r in risks}
    assert "poly_di_land" in rule_ids
    assert "poly_dei_must" in rule_ids
    assert "poly_juan_cage" in rule_ids
    assert "poly_ji_supply" in rule_ids
    assert "poly_fen_divide" in rule_ids
    assert "poly_zhong_farm" in rule_ids
    assert "poly_cha_diff" in rule_ids
    assert "poly_kuai_finance" in rule_ids
    print("✅ test_multi_category_risk_detection passed!")


def test_comprehensive_tts_self_healing():
    # 3. 测试 TTS 送读流全量自愈
    raw_text = "流转地与净地得先查清，猪圈要修好，农产品供给要稳定，会计把价差算明白。"
    healed, records = polyphone_defense.heal_polyphone_text_for_tts(raw_text)
    
    assert "流转土地" in healed
    assert "净土地" in healed
    assert "必须" in healed
    assert "猪栏" in healed
    assert "供应" in healed
    assert "财务会计" in healed
    assert "价格差距" in healed
    assert len(records) >= 6
    
    # 验证目标用例：整块好地、找好地、连片好地送读自愈
    target_sentence = "想在成都周边找二三十亩整块好地搞种植"
    healed_target, target_records = polyphone_defense.heal_polyphone_text_for_tts(target_sentence)
    assert "整块好土地" in healed_target
    assert len(target_records) >= 1
    
    # 验证 api_video.normalize_pronunciation_for_tts 集成
    video_tts_text = api_video.normalize_pronunciation_for_tts(raw_text)
    assert "流转土地" in video_tts_text
    assert "净土地" in video_tts_text
    assert "必须" in video_tts_text
    assert "财务会计" in video_tts_text
    
    target_video_text = api_video.normalize_pronunciation_for_tts(target_sentence)
    assert "整块好土地" in target_video_text

    # 验证一分钱不被误转换为一划分钱
    money_sentence = "投入几十上百万建的设施连一分钱补偿都拿不到"
    healed_money, _ = polyphone_defense.heal_polyphone_text_for_tts(money_sentence)
    assert "一分钱" in healed_money
    assert "一划分钱" not in healed_money

    print("✅ test_comprehensive_tts_self_healing passed!")


def test_qa_polyphone_report_output():
    # 4. 测试全景体检报告输出
    text = "流转地别只看租金，得注意猪圈防冻。"
    report = polyphone_defense.check_polyphone_safety_report(text)
    
    assert report["total_polyphonic_chars"] > 0
    assert report["total_risk_words"] >= 2
    assert len(report["self_healing_records_tts"]) >= 2
    assert "流转土地" in report["auto_healed_tts_text"]
    assert "必须" in report["auto_healed_tts_text"]
    
    qa_res = check_content_quality(text, title="多音字自愈综合测试")
    poly_checks = [c for c in qa_res["checks"] if c["item"] == "polyphone_risk"]
    assert len(poly_checks) >= 2
    print("✅ test_qa_polyphone_report_output passed!")


if __name__ == "__main__":
    test_full_character_scan()
    test_multi_category_risk_detection()
    test_comprehensive_tts_self_healing()
    test_qa_polyphone_report_output()
    print("\n🎉 ALL UNIVERSAL POLYPHONE DEFENSE & SELF-HEALING TESTS PASSED!")
