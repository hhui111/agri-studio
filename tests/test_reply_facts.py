import sys
from pathlib import Path
sys.path.insert(0, str(Path.home() / ".openclaw/skills/douyin-social-bot/scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reply_facts as rf
import sync_bot_leads as s

LEDGER = {
    "YLHTD2026091501": {"id": "e5964e4d2b0f", "ylh_id": "YLHTD2026091501", "title": "青白江城厢镇25亩",
                        "address": "四川省成都市青白江区城厢镇某村3组", "area": "25亩", "price": "800元/亩/年",
                        "phone": "13800000000",
                        "resource_fields": {"产业类型": "一般农田、园地、林地", "产业用途": "粮食、药材", "土地租金": "800",
                                            "通行条件": "农用货车可达", "水源保障": "地下水、蓄水池、河流水",
                                            "电力保障": "三相电", "配套设施": "水电齐全"}},
    "YLHSS2026070301": {"id": "b", "ylh_id": "YLHSS2026070301", "title": "双流彭镇30亩苗圃",
                        "address": "四川省成都市双流区彭镇", "area": "30亩", "price": "1650"},
}
VIDEOS = [
    {"video_id": "v1", "platform": "douyin", "title": "替老乡发条视频！25亩青白江秀川河边的地出租", "ylh_id": "YLHTD2026091501",
     "lead_keyword": "【红线】", "facts": {"rent_price": "1100元", "risk_points": ["不得建永久建筑"]}},
    {"video_id": "v2", "platform": "douyin", "title": "青白江25亩这块地到底值不值", "ylh_id": "YLHTD2026091501"},
    {"video_id": "v3", "platform": "douyin", "title": "同一个标题的两个资源视频测试", "ylh_id": "YLHTD2026091501"},
    {"video_id": "v4", "platform": "douyin", "title": "同一个标题的两个资源视频测试", "ylh_id": "YLHSS2026070301"},
    {"video_id": "v5", "platform": "douyin", "title": "农村流转土地的三个大坑一定要看", "ylh_id": ""},
    {"video_id": "v6", "platform": "wechat", "title": "视频号专属的一条土地视频内容", "ylh_id": "YLHSS2026070301"},
]

def comment(title, **kw):
    return rf.resolve_comment_attribution(title, videos=VIDEOS, ledger=LEDGER, **kw)

def private(msg, **kw):
    kw.setdefault("history_rows", [])
    return rf.resolve_private_attribution(msg, videos=VIDEOS, ledger=LEDGER, **kw)

MATCHED = comment("替老乡发条视频！25亩青白江秀川河边的地出租")
UNMATCHED = comment("")

# ---- 归属 ----
def test_exact_title_uses_ledger_price_not_old_video_price():
    assert MATCHED["status"] == "matched" and MATCHED["ylh_id"] == "YLHTD2026091501"
    assert MATCHED["resource_id"] == "e5964e4d2b0f"
    assert MATCHED["facts"]["rent_price"] == "800元/亩/年"
    assert MATCHED["facts"]["risk_points"] == ["不得建永久建筑"]

def test_truncated_page_title_matches():
    assert comment("替老乡发条视频！25亩青白江秀川河")["status"] == "matched"

def test_short_title_does_not_substring_match():
    assert comment("25亩青白江")["status"] != "matched" or comment("25亩青白江")["method"] == "title_ledger"

def test_same_title_two_resources_is_ambiguous():
    att = comment("同一个标题的两个资源视频测试")
    assert att["status"] == "ambiguous" and not att["ylh_id"] and not att["facts"]

def test_video_without_resource_is_video_only():
    att = comment("农村流转土地的三个大坑一定要看")
    assert att["status"] == "video_only" and att["video_id"] == "v5" and not att["facts"]

def test_unknown_video_stays_unmatched_for_resource():
    att = comment("今天讲一个和地块无关的内容")
    assert att["status"] == "video_only" and att["video_title"] and not att["ylh_id"]

def test_unverified_page_is_unmatched():
    att = comment("替老乡发条视频！25亩青白江秀川河边的地出租", verified=False)
    assert att["status"] == "unmatched" and not att["ylh_id"]

def test_sensitive_fields_not_exposed():
    text = str(MATCHED["facts"])
    assert "13800000000" not in text and "3组" not in text and "某村" not in text

def test_private_by_keyword_id_and_location():
    assert private("【红线】")["method"] == "lead_keyword"
    assert private("YLHTD2026091501 这个还在吗")["method"] == "message_ylh_id"
    assert private("彭镇那块地多少钱")["ylh_id"] == "YLHSS2026070301"

def test_private_no_signal_is_unmatched():
    assert private("你好，地还在吗")["status"] == "unmatched"

def test_private_inherits_recent_comment_only():
    from datetime import datetime, timedelta
    row = {"account": "1", "nickname": "甲", "timestamp": datetime.now().isoformat(), "decision": {"attribution": MATCHED}}
    assert private("多少钱", account="1", nickname="甲", history_rows=[row])["method"] == "inherited_from_comment"
    assert private("多少钱", account="1", nickname="乙", history_rows=[row])["status"] == "unmatched"
    old = dict(row, timestamp=(datetime.now() - timedelta(days=45)).isoformat())
    assert private("多少钱", account="1", nickname="甲", history_rows=[old])["status"] == "unmatched"

# ---- 事实校验：真实问题样本 ----
def bad(msg, draft, att):
    return not rf.check_reply_facts(msg, draft, att)["passed"]

def test_land_use_affirmation_blocked():
    assert bad("可以建大棚不", "老板，建大棚稳当得很，直接私信我", MATCHED)
    assert bad("能种果树吗", "可以种，私信聊", MATCHED)

def test_land_use_cautious_passes():
    draft = rf.safe_reply("评论/通知", "可以建大棚不", MATCHED)
    assert not bad("可以建大棚不", draft, MATCHED) and len(draft) <= 42

def test_unconfirmed_price_blocked():
    assert bad("550元能租到吗", "老板，550确实能租到，私信我", UNMATCHED)
    assert bad("550元能租到吗", "老板，550确实能租到，私信我", MATCHED)

def test_correct_price_and_area_pass():
    assert not bad("多少钱一亩", "老板，这块800元一亩，私信我细聊", MATCHED)
    assert not bad("有多少亩", "老板，这块25亩，直接私信我", MATCHED)

def test_wrong_price_and_area_blocked():
    assert bad("多少钱", "这块1100元一亩", MATCHED)
    assert bad("有多少亩", "这块30亩", MATCHED)

def test_unmatched_must_not_state_facts():
    for draft in ["这块25亩", "租金800元一亩", "在青白江", "水路电路都稳当", "大车直达田边", "手头还有大块地", "实拍视频发你"]:
        assert bad("这地怎么样", draft, UNMATCHED), draft

def test_location_conflict_blocked():
    assert bad("双流有育苗的地吗", "有的，实拍视频发你", MATCHED)
    assert bad("双流有育苗的地吗", "双流能租到，私信", UNMATCHED)

def test_inventory_claim_blocked_even_when_matched():
    assert bad("还有别的吗", "手头还有大块地，私信我", MATCHED)

def test_supported_infrastructure_passes_and_unsupported_blocked():
    assert not bad("有电吗", "有三相电，水电齐全，私信细聊", MATCHED)
    assert bad("排水怎么样", "排水顺畅，私信聊", MATCHED)

def test_land_type_claim_needs_evidence():
    assert bad("林地？", "老板好，视频这块是园地，直接私信我", UNMATCHED)
    assert not bad("什么地", "这块是一般农田、园地，直接私信我", MATCHED)

def test_vendor_pitch_is_not_land_use_question():
    assert not rf.is_land_use_question("你好老板，需要建养殖大棚是吗，我们是按平方收费的")
    assert rf.is_land_use_question("能不能种植果树？")
    assert rf.is_land_use_question("草坪可不可以种")

def test_client_own_number_may_be_repeated():
    assert not bad("我想要50亩", "老板要50亩是吧？种什么？", UNMATCHED)

def test_plain_reply_passes():
    assert not bad("这地在哪", "老板想找哪个区域？直接私信我", UNMATCHED)

def test_safe_reply_always_passes_own_check():
    for msg in ["可以建大棚不", "550元能租到吗", "双流有育苗的地吗", "有多少亩", "多少钱", "在哪里", "能挖鱼塘吗"]:
        for att in (MATCHED, UNMATCHED):
            for src in ("评论/通知", "私信"):
                draft = rf.safe_reply(src, msg, att)
                assert not bad(msg, draft, att), (msg, att["status"], src, draft)
                if src == "评论/通知":
                    assert len(draft) <= 42, draft

# ---- 线索同步 ----
def row(msg, **kw):
    return {"direction": "incoming", "account": "1", "nickname": "甲", "message": msg,
            "timestamp": "2026-10-01T10:00:00", "source_type": "评论/通知", "decision": {"customer_type": "资源方"}, **kw}

GOOD = "有需要桃园的老板不，绵阳盐亭县永泰镇玉城村，80亩"

def test_row_attribution_only_carries_resource_when_matched():
    a = s.row_attribution({"attribution_status": "video_only", "video_title": "T", "ylh_id": "Y", "resource_id": "R"})
    assert a["video_title"] == "T" and not a["ylh_id"] and not a["resource_id"]
    b = s.row_attribution({"attribution_status": "matched", "video_title": "T", "ylh_id": "Y", "resource_id": "R"})
    assert b["ylh_id"] == "Y" and b["resource_id"] == "R"

def test_collect_people_keeps_attribution():
    fields = {"attribution_status": "matched", "video_title": "T", "video_id": "v", "ylh_id": "Y", "resource_id": "R"}
    people, _ = s.collect_people([row(GOOD, **fields)], [])
    assert s.best_attribution(people[("1", "甲")])["ylh_id"] == "Y"

def test_old_rows_have_no_attribution():
    people, _ = s.collect_people([row(GOOD)], [])
    assert s.best_attribution(people[("1", "甲")]) == {}

def test_correcting_a_wrong_price_is_allowed():
    assert not bad("550元能租到吗", "老板，这块地是800，550确实租不下来，私信我", MATCHED)

def test_sync_writes_attribution_and_skips_guessing(tmp_path, monkeypatch):
    import json
    import api_client_conversion as cc
    monkeypatch.setattr(cc, "LEADS_FILE", tmp_path / "pool.jsonl")
    fields = {"attribution_status": "matched", "video_title": "T", "video_id": "v", "ylh_id": "YLHTD2026091501", "resource_id": "R",
              "attribution_method": "video_title_exact"}
    rows = [row(GOOD, **fields), row("我有50亩地要流转，在资阳雁江", nickname="乙", attribution_status="unmatched")]
    chat = tmp_path / "chat.jsonl"
    chat.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    empty = tmp_path / "leads.jsonl"
    empty.write_text("", encoding="utf-8")
    s.sync(apply=True, chat_path=chat, leads_path=empty)
    pool = {r["speaker"]: r for r in cc._read_leads()}
    assert pool["甲"]["ylh_id"] == "YLHTD2026091501" and pool["甲"]["video_title"] == "T"
    assert not pool["乙"].get("ylh_id")
