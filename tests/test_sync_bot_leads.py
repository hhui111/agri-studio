import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import api_client_conversion as cc
import sync_bot_leads as s

def row(msg, nick="甲", ctype="资源方", acct="1", **kw):
    return {"direction": "incoming", "account": acct, "nickname": nick, "message": msg,
            "timestamp": "2026-10-01T10:00:00", "source_type": "私信",
            "decision": {"customer_type": ctype}, **kw}

GOOD = "有需要桃园的老板不，绵阳盐亭县永泰镇玉城村，80亩"

def people(rows, leads=()):
    return s.collect_people(rows, list(leads))

def test_keeps_real_supply_message():
    p, _ = people([row("昨天 11:03 " + GOOD)])
    assert ("1", "甲") in p and not p[("1", "甲")]["messages"][0]["text"].startswith("昨天")

def test_rejects_noise_ads_and_own_replies():
    for msg in ["欢迎您的咨询，我们竭诚为您服务！", "收到用户催回复提醒，请尽快回复",
                "收到，盐亭这80亩桃园是您要流转吗？方便说下是出租还是转让",
                "宁津县宏泰温控设备厂：需要升温锅炉方面请联系13800000000",
                "您好，请加我微：abc12345"]:
        p, _ = people([row(msg, phones=["13800000000"])])
        assert not p, msg

def test_ad_contact_never_reaches_person():
    p, _ = people([row(GOOD), row("设备厂请联系13800000000", phones=["13800000000"])])
    assert p[("1", "甲")]["phone"] == ""

def test_bad_nickname_and_competitor_and_test_row_excluded():
    p, st = people([row(GOOD)] * s.MAX_MESSAGES_PER_NICKNAME)
    assert not p and st["unreliable_nickname"]
    leads = [{"id": "comp_1", "nickname": "乙", "message": GOOD, "source_type": "竞品热评截流"},
             {"id": "dy_12345", "nickname": "丙", "message": GOOD}]
    p, st = people([], leads)
    assert not p and st["competitor"] == 1 and st["test"] == 1

def test_author_reply_in_thread_excluded():
    blob = "能建设大棚？ 3天前·四川 0 分享 回复 某公司 作者 ... 这附近还有一个22亩的可以建 3天前·四川 0 分享"
    p, _ = people([row(blob), row("这附近还有一个22亩的可以建", nick="乙")])
    assert not p

def test_sync_is_idempotent_and_keeps_two_people(tmp_path, monkeypatch):
    monkeypatch.setattr(cc, "LEADS_FILE", tmp_path / "pool.jsonl")
    chat = tmp_path / "chat.jsonl"
    import json
    chat.write_text(json.dumps(row(GOOD), ensure_ascii=False) + "\n", encoding="utf-8")
    empty = tmp_path / "leads.jsonl"
    empty.write_text("", encoding="utf-8")
    first = s.sync(apply=True, chat_path=chat, leads_path=empty)
    second = s.sync(apply=True, chat_path=chat, leads_path=empty)
    rows = cc._read_leads()
    assert first["new"] == 1 and second["new"] == 0 and second["unchanged"] == 1 and len(rows) == 1
    assert rows[0]["source_evidence"]["type"] == "platform_dm" and rows[0]["channel"] == "douyin_dm"


def test_expand_replies_suffix_stripped():
    assert s.clean_message("能不能种树 展开1条回复") == "能不能种树"


def test_inquiry_comments_enter_even_when_unlabelled():
    for msg in ["550元？能租到吗？", "可分租不", "双流区有个育苗基地在哪里，求一个推荐", "有多少亩？"]:
        p, _ = people([row(msg, ctype="待判断")])
        assert p, msg


def test_promos_and_chatter_stay_out():
    for msg in ["土壤板结不透气？试试腐植酸+海藻素，三天土就暄了", "化肥越用越多产量上不去？磷素活化剂把锁住的磷钾抠出来，省肥两成",
                "土工材料记得找我", "终于看你更新视频了，不容易啊", "农民禁止在地里随意大小便，影响环境卫生。"]:
        p, _ = people([row(msg, ctype="待判断")])
        assert not p, msg


def test_inquiry_from_ad_label_stays_out():
    p, _ = people([row("你们价格多少钱", ctype="广告/代运营")])
    assert not p


def test_solicitations_and_chatter_with_inquiry_words_stay_out():
    for msg in ["您好，请留下联系方式，稍后我会尽快联系您！", "留下联系方式", "@在哪里", "曹让荣也在哪儿吗？",
                "老板好，帮门店做抖音同城曝光，有意向可以留个联系方式细聊",
                "您好！了解到您对育苗设备的需求，我们的多功能育苗托盘在价格和实用性上都非常出色，进我们主页看一下"]:
        p, _ = people([row(msg, ctype="待判断")])
        assert not p, msg
