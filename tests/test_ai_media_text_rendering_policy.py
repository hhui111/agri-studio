import api_ai_media_generation
import api_daily_ops


def test_global_media_prompt_keeps_text_bearing_objects_semantically_real():
    policy = api_ai_media_generation.AI_MEDIA_TEXT_RENDERING_REQUIREMENTS

    assert "文字载体" in policy
    assert "远景" in policy
    assert "虚焦" in policy
    assert "不得生成空白白纸" in policy
    assert "禁止文字、字幕" not in api_ai_media_generation.AI_MEDIA_QUALITY_REQUIREMENTS


def test_daily_variant_prompt_for_document_avoids_blank_paper_instruction():
    meta = {
        "anchors": [{
            "sentence": "当地有规范文本流程可以参考",
            "anchor": "展示规范的纸质配套文本",
            "shot_type": "特写",
            "key_number": "",
        }],
        "geo_enable": "四川成都平原",
        "geo_neg": "",
        "topic": "土地流转",
        "title": "合同边界怎么判断",
        "role": "农业信息核验",
    }

    prompt = api_daily_ops._build_variant_prompt(meta, 0)

    assert "允许文字载体真实存在" in prompt
    assert "文字内容不可辨识" in prompt
    assert "不得把纸张、合同、证件、书本、牌匾或屏幕生成纯空白" in prompt
    assert "禁止载体正面铺满画幅" in prompt
    assert "严禁纯白纸、无字红本和空白屏幕" in prompt
    assert "画面禁止出现任何清晰文字" not in prompt


def test_content_filter_fallback_preserves_document_semantics():
    prompt = "农户翻看土地承包证、合同文件和登记材料"

    sanitized = api_ai_media_generation._aggressive_sanitize_sensitive_terms(prompt)

    assert "纸质资料" in sanitized
    assert "装订资料" in sanitized
    assert "排版纹理" in sanitized
    assert sanitized.strip()


def test_legacy_enhanced_prompt_is_upgraded_instead_of_returned_unchanged():
    legacy = (
        "质量要求：真实摄影。多个人物面部不雷同。"
        "禁止文字、字幕、水印、logo、二维码、手机号、证件号、清晰屏幕界面文字和畸形手指。"
    )

    enhanced = api_ai_media_generation.enhance_media_prompt(legacy)

    assert "不得生成空白白纸" in enhanced
    assert "文字载体真实存在" in enhanced
    assert "禁止文字、字幕" not in enhanced


def test_strict_image_binding_is_a_hard_visual_audit_gate():
    mismatch = {
        "score": 92,
        "issues": [],
        "safety_issues": [],
        "strict_binding_required": True,
        "binding_passed": False,
    }
    matched = {
        "score": 92,
        "issues": [],
        "safety_issues": [],
        "strict_binding_required": True,
        "binding_passed": True,
    }

    assert api_ai_media_generation._visual_audit_passed(mismatch) is False
    assert "图片与严格绑定主体/实体不一致" in mismatch["fatal_issues"]
    assert api_ai_media_generation._visual_audit_passed(matched) is True
