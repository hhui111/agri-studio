"""发布稿事实词必须能在底稿或事实源里连续对上。"""

from fact_span import draft_is_grounded, grounded_replacement, ungrounded_publish_tokens


def test_numbers_copied_from_the_source_stay():
    base = "青白江地块 38亩，转让费 12万元，按第十七条核对。"
    new = "这块地 38 亩，费用 12万元，先看第十七条。"
    assert draft_is_grounded(new, base)
    assert ungrounded_publish_tokens(new, base) == []


def test_invented_amount_phone_and_article_are_rejected():
    base = "签合同前先核对权属和用途。"
    new = "这块地38亩，电话13800138000，按第十七条能补1200元。"
    missing = ungrounded_publish_tokens(new, base)
    assert "38亩" in missing
    assert "13800138000" in missing
    assert any("十七条" in token for token in missing)
    assert "1200元" in missing
    assert grounded_replacement(new, base) == ""


def test_abstract_mode_drops_a_draft_that_keeps_a_number():
    base = "青白江 38亩"
    new = "还是这 38亩，换个说法。"
    assert draft_is_grounded(new, base, abstract=True) is False
    assert draft_is_grounded("这类地块先看现场。", base, abstract=True) is True


def test_fact_source_can_supply_a_number_the_base_lacks():
    new = "现场 38亩，其余再核。"
    assert draft_is_grounded(new, "先看现场。", fact_source="档案：38亩平整地")
    assert draft_is_grounded(new, "先看现场。", fact_source="") is False


def test_prohibited_promises_are_detected_and_sanitized():
    from fact_span import detect_prohibited_promises, sanitize_prohibited_promises
    dirty = "投资这个项目稳赚不赔，我们包回收，保证增产！"
    found = detect_prohibited_promises(dirty)
    assert "稳赚不赔" in found
    assert "包回收" in found
    assert "保证增产" in found

    clean = sanitize_prohibited_promises(dirty)
    assert "稳赚不赔" not in clean
    assert "包回收" not in clean
    assert "保证增产" not in clean
    assert "具备良好收益潜力" in clean
    assert "建议签订规范回收协议" in clean
    assert "有助于提升综合产量" in clean


def test_audit_and_sanitize_script_neutralizes_ungrounded_subsidies():
    from fact_span import audit_and_sanitize_script
    raw = "现在种植这个品种稳赚不赔，国家补贴5000元，电话13912345678。"
    res = audit_and_sanitize_script(raw, base_text="欢迎咨询三农品种。")
    assert res["modified"] is True
    assert "稳赚不赔" not in res["clean_text"]
    assert "5000元" not in res["clean_text"]
    assert "13912345678" not in res["clean_text"]
    assert "具体补贴标准以当地政策申报细则为准" in res["clean_text"]

