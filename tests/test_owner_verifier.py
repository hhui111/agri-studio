import pytest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_DIR = ROOT.parent / "active_mining"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(MODULE_DIR) not in sys.path:
    sys.path.insert(0, str(MODULE_DIR))

from owner_verifier import analyze_resource_clustering, verify_owner_lead


def test_single_resource_owner_verified():
    # 模拟真实业主：5 条视频全都在发自己家的同一个 30 亩鱼塘
    titles = [
        "自家30亩鱼塘急转，水电路三通，带看随时",
        "今天给鱼塘抽水清塘，准备交接给下一个老板",
        "带朋友来看我们这个鱼塘，水质非常好",
        "鱼塘边的小房子重新收拾了一下，住人没问题",
        "30亩鱼塘最后几天，诚心要的来谈",
    ]
    res = analyze_resource_clustering(titles)
    assert res["verified"] is True
    assert res["is_single_resource"] is True
    assert res["is_broker"] is False
    assert res["dominant_topic"] == "鱼塘"
    assert res["focus_ratio"] >= 0.8


def test_broker_detected_and_filtered():
    # 模拟中介：5 条视频涵盖 5 个不同区县和不同资产，带中介词
    titles = [
        "双流区50亩优质耕地低价流转，代运营一手货源",
        "金堂县80亩柑橘果园转让，厂家直供",
        "蒲江县30亩茶园整体出租，加微信谈合作",
        "大邑县养殖场猪舍出租",
        "崇州市设施农业大棚招租",
    ]
    res = analyze_resource_clustering(titles)
    assert res["verified"] is True
    assert res["is_broker"] is True
    assert res["is_single_resource"] is False


def test_verify_owner_lead_promotes_single_owner():
    lead = {
        "id": "test_lead_1",
        "platform": "douyin",
        "nickname": "老张养鱼",
        "label": "owner",
        "score": 3,
        "reasons": ["业主:有鱼塘"],
    }
    sample_titles = [
        "老张自家鱼塘转让第1天",
        "鱼塘环境实拍，30亩大塘",
        "鱼塘喂鱼日常，诚心流转",
    ]
    verified_lead = verify_owner_lead(lead, sample_titles)
    assert verified_lead["is_single_resource_owner"] is True
    assert verified_lead["score"] == 4
    assert "【一手业主·多视频验真】" in verified_lead["reasons"]


def test_verify_owner_lead_filters_broker():
    lead = {
        "id": "test_lead_2",
        "platform": "douyin",
        "nickname": "土地流转小王",
        "label": "owner",
        "score": 3,
        "reasons": ["业主:流转土地"],
    }
    broker_titles = [
        "成都双流土地流转",
        "绵阳三台果园出租",
        "自贡荣县鱼塘转让",
    ]
    verified_lead = verify_owner_lead(lead, broker_titles)
    assert verified_lead["is_broker"] is True
    assert verified_lead["label"] == "peer"
    assert verified_lead["status"] == "filtered_broker"
