import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import api_daily_ops
import api_video


def test_default_config():
    cfg = api_daily_ops.DEFAULT_PATH_CONFIG
    assert cfg["real_cover"]["cover_type"] == "poster", f"Expected poster, got {cfg['real_cover']['cover_type']}"
    assert cfg["real_cover"]["ending_type"] == "remotion", f"Expected remotion, got {cfg['real_cover']['ending_type']}"
    assert cfg["ai_cover"]["cover_type"] == "auto", f"Expected auto, got {cfg['ai_cover']['cover_type']}"
    assert cfg["ai_cover"]["ending_type"] == "auto", f"Expected auto, got {cfg['ai_cover']['ending_type']}"
    print("✅ test_default_config passed")


def test_normalize_path_cover():
    # 真实素材归一化测试
    real_norm = api_daily_ops._normalize_path_cover({}, api_daily_ops.DEFAULT_PATH_CONFIG["real_cover"], is_ai=False)
    assert real_norm["cover_type"] == "poster", f"Expected poster, got {real_norm['cover_type']}"
    assert real_norm["ending_type"] == "remotion", f"Expected remotion, got {real_norm['ending_type']}"

    real_custom = api_daily_ops._normalize_path_cover({"cover_type": "policy", "ending_type": "policy"}, {}, is_ai=False)
    assert real_custom["cover_type"] == "policy"
    assert real_custom["ending_type"] == "policy"

    # AI 素材归一化测试（严禁包含 poster 与 remotion）
    ai_polluted = api_daily_ops._normalize_path_cover({"cover_type": "poster", "ending_type": "remotion"}, {}, is_ai=True)
    assert ai_polluted["cover_type"] == "auto", f"Expected auto, got {ai_polluted['cover_type']}"
    assert ai_polluted["ending_type"] == "auto", f"Expected auto, got {ai_polluted['ending_type']}"

    ai_valid = api_daily_ops._normalize_path_cover({"cover_type": "technique", "ending_type": "technique"}, {}, is_ai=True)
    assert ai_valid["cover_type"] == "technique"
    assert ai_valid["ending_type"] == "technique"
    print("✅ test_normalize_path_cover passed")


def test_auto_match_cover_type():
    # 真实素材或允许 poster 时，招租/出租命中海报
    res_poster = api_daily_ops._auto_match_cover_type("四川土地出租转让优质果园", "招商招租联系电话", allow_poster=True)
    assert res_poster == "poster", f"Expected poster, got {res_poster}"

    # AI 素材时，同样标题文案绝对不返回 poster
    res_ai = api_daily_ops._auto_match_cover_type("四川土地出租转让优质果园", "招商招租联系电话", allow_poster=False)
    assert res_ai != "poster", f"AI matched poster! Got {res_ai}"
    assert res_ai in ("policy", "technique", "market", "experience"), f"Unexpected category: {res_ai}"

    # 农技文案
    res_tech = api_daily_ops._auto_match_cover_type("柑橘修剪施肥技术方法要点", "农技实操教学", allow_poster=False)
    assert res_tech == "technique", f"Expected technique, got {res_tech}"
    print("✅ test_auto_match_cover_type passed")


def test_resolve_outro_for_cover():
    # 允许 remotion
    assert api_daily_ops.resolve_outro_for_cover("poster", allow_remotion=True) == "remotion"
    assert api_daily_ops.resolve_outro_for_cover("policy", allow_remotion=True) == "policy"

    # AI 素材不允许 remotion
    assert api_daily_ops.resolve_outro_for_cover("poster", allow_remotion=False) != "remotion"
    assert api_daily_ops.resolve_outro_for_cover("auto", allow_remotion=False) != "remotion"
    assert api_daily_ops.resolve_outro_for_cover("policy", allow_remotion=False) == "policy"
    assert api_daily_ops.resolve_outro_for_cover("technique", allow_remotion=False) == "technique"
    print("✅ test_resolve_outro_for_cover passed")


def test_build_daily_rows():
    resources = [{
        "id": "res_001",
        "title": "宜宾茶园500亩长期承包经营权转让",
        "intent": "寻找有实力的农业企业或种植大户合作承包整片茶园，交通便利水电齐全",
        "transaction_method": "出租转让承包",
        "category": "land",
        "area": "500亩",
        "address": "四川省宜宾市翠屏区",
        "price": "面议",
    }]
    videos = [{
        "video_id": "vid_001",
        "title": "果树冬季修剪管理技术与施肥要点教学",
        "asr_text": "今天给大家详细讲解果树冬季修剪管理技术要点，首先要注意剪除病虫枝和枯枝，保留强壮的主干与透光枝条，配合有机肥料深施。",
        "asr_status": "cleaned",
        "source": "douyin",
        "usable_for_ai": True,
        "account_plan_key": "acc_01",
    }]
    path_cfg = {
        "real_count": 1,
        "ai_count": 1,
        "real_cover": {"cover_type": "poster", "ending_type": "remotion"},
        "ai_cover": {"cover_type": "auto", "ending_type": "auto"},
    }
    rows, _, _, meta = api_daily_ops._build_daily_rows(videos=videos, resources=resources, path_cfg=path_cfg)
    assert len(rows) == 2, f"Expected 2 rows, got {len(rows)}"

    real_row = [r for r in rows if r.get("raw", {}).get("path_lane") == "real"][0]
    ai_row = [r for r in rows if r.get("raw", {}).get("path_lane") == "ai"][0]

    real_override = real_row.get("raw", {}).get("cover_outro_override", {})
    ai_override = ai_row.get("raw", {}).get("cover_outro_override", {})

    assert real_override.get("cover_type") == "poster", f"Real row cover should be poster, got {real_override.get('cover_type')}"
    assert real_override.get("ending_type") == "remotion", f"Real row ending should be remotion, got {real_override.get('ending_type')}"

    assert ai_override.get("cover_type") in ("auto", "policy", "technique", "market", "experience", "none"), f"AI cover was invalid: {ai_override.get('cover_type')}"
    assert ai_override.get("cover_type") != "poster", "AI row must not be poster!"
    assert ai_override.get("ending_type") != "remotion", "AI row must not be remotion!"
    print("✅ test_build_daily_rows passed")


def test_update_daily_row_override():
    # 测试在 update_daily_row_override 中防 AI 污染（备份并恢复原有文件）
    orig_exists = api_daily_ops.CURRENT_RUN_FILE.exists()
    orig_bytes = api_daily_ops.CURRENT_RUN_FILE.read_bytes() if orig_exists else None
    try:
        dummy_run = {
            "run_id": "test_run",
            "rows": [
                {
                    "row_index": 0,
                    "title": "真实茶园出租",
                    "copywriting": "真实素材详情",
                    "is_ai": False,
                    "raw": {
                        "path_lane": "real",
                        "cover_outro_override": {"cover_type": "poster", "ending_type": "remotion"},
                    }
                },
                {
                    "row_index": 1,
                    "title": "AI 农技施肥指导",
                    "copywriting": "如何高效施肥",
                    "is_ai": True,
                    "raw": {
                        "path_lane": "ai",
                        "cover_outro_override": {"cover_type": "auto", "ending_type": "auto"},
                    }
                }
            ]
        }
        api_daily_ops._write_json(api_daily_ops.CURRENT_RUN_FILE, dummy_run)

        # 尝试给真实素材设 auto -> 应解析为 poster 与 remotion
        res_real = api_daily_ops.update_daily_row_override(0, key="cover_type", value="auto")
        assert res_real["success"] is True
        assert res_real["cover_type"] == "poster"
        assert res_real["ending_type"] == "remotion"

        # 尝试非法给 AI 素材注入 poster -> 必须被强制清洗为 auto，且智能解析出的不是 poster
        res_ai_polluted = api_daily_ops.update_daily_row_override(1, key="cover_type", value="poster")
        assert res_ai_polluted["success"] is True
        assert res_ai_polluted["cover_type"] != "poster", f"AI row was allowed to be poster! {res_ai_polluted}"
        assert res_ai_polluted["ending_type"] != "remotion", f"AI row was allowed to have remotion ending! {res_ai_polluted}"
        print("✅ test_update_daily_row_override passed")
    finally:
        if orig_exists and orig_bytes is not None:
            api_daily_ops.CURRENT_RUN_FILE.write_bytes(orig_bytes)
        elif not orig_exists and api_daily_ops.CURRENT_RUN_FILE.exists():
            api_daily_ops.CURRENT_RUN_FILE.unlink()


def main():
    test_default_config()
    test_normalize_path_cover()
    test_auto_match_cover_type()
    test_resolve_outro_for_cover()
    test_build_daily_rows()
    test_update_daily_row_override()
    print("\n🎉 ALL TESTS PASSED! 真实素材与AI素材封面片尾分流逻辑验证完全正确。")


if __name__ == "__main__":
    main()
