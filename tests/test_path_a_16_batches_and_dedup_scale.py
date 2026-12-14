"""路径A 16批扩产改造与防重话题池扩容隔离单元测试。只用临时目录与内存数据，不读写线上台账。"""
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent)]

import real_shot_dedup as dedup  # noqa: E402
import resource_batches as rb  # noqa: E402


def test_is_batch_theme_supports_two_digit_batches():
    for i in range(1, 17):
        assert rb.is_batch_theme(f"batch_{i:02d}") is True
    assert rb.is_batch_theme("batch_99") is True
    assert rb.is_batch_theme("batch_00") is False
    assert rb.is_batch_theme("batch_1") is False
    assert rb.is_batch_theme("harvest") is False
    assert rb.is_batch_theme("") is False


def test_import_existing_16_batches_does_not_truncate(tmp_path):
    batch_root = tmp_path / "01_分批制作素材库"
    batch_root.mkdir(parents=True)
    for i in range(1, 17):
        d = batch_root / f"Batch_{i:02d}_主题{i:02d}"
        d.mkdir()
        (d / f"img_{i:02d}.jpg").write_bytes(f"img-{i}".encode())

    imported = rb._import_existing_batches(batch_root)
    assert len(imported) == 16
    assert [b["id"] for b in imported] == [f"batch_{i:02d}" for i in range(1, 17)]


def test_sync_resource_batches_keeps_4_for_small_and_16_for_large(tmp_path):
    # 1. 存量小地块（12 张图）新建清单默认仍只建 4 批
    small_asset = tmp_path / "small" / "YLHTD2026000001_测试小地"
    small_imgs = small_asset / rb.PUBLIC_DIR / "images"
    small_imgs.mkdir(parents=True)
    for i in range(12):
        (small_imgs / f"pic_{i:02d}.jpg").write_bytes(f"small-{i}".encode())

    with patch("storage_paths.RESOURCE_ASSET_ROOT", tmp_path / "small"):
        rep_small = rb.sync_resource_batches("YLHTD2026000001", use_ai=False, allow_slice=False)
    assert rep_small["success"] is True
    assert len(rep_small["batches"]) == 4

    # 2. 大库（256 个不重叠素材）新建清单自动扩至 16 批（不截断）
    large_asset = tmp_path / "large" / "YLHTD2026000002_测试大地"
    large_imgs = large_asset / rb.PUBLIC_DIR / "images"
    large_imgs.mkdir(parents=True)
    for i in range(256):
        (large_imgs / f"pic_{i:03d}.jpg").write_bytes(f"large-{i}".encode())

    with patch("storage_paths.RESOURCE_ASSET_ROOT", tmp_path / "large"):
        rep_large = rb.sync_resource_batches("YLHTD2026000002", use_ai=False, allow_slice=False)
    assert rep_large["success"] is True
    assert len(rep_large["batches"]) == 16
    assert all(b["count"] == 16 and b["status"] == "ready" for b in rep_large["batches"])


def test_cut_slices_adds_guard_interval(tmp_path):
    src = tmp_path / "YLHTD2026000003_现场视频_01.mp4"
    src.write_bytes(b"fake-video")
    slice_dir = tmp_path / "slices"
    cmds = []

    def fake_run(cmd, **_kwargs):
        cmds.append(cmd)
        Path(cmd[-1]).write_bytes(b"slice")

    with patch.object(rb, "probe_duration", return_value=14.0), \
         patch.object(rb.subprocess, "run", side_effect=fake_run):
        made = rb.cut_slices(src, slice_dir, seconds=4.5, limit=8)

    assert len(made) == 3
    for cmd in cmds:
        t_idx = cmd.index("-t") + 1
        assert float(cmd[t_idx]) == pytest.approx(4.40, abs=1e-6)


def test_overlaps_allows_ffmpeg_rounding_but_blocks_real_overlap():
    # 相邻切片：实际时长 4.5045s 略超 4.5s（相差 4.5ms）不应误报重叠
    s1 = ("vid01", 0.0, 4.5045)
    s2 = ("vid01", 4.5, 9.0045)
    assert dedup._overlaps(s1, s2) is False

    # 真正相同的切片必须拦截
    assert dedup._overlaps(("vid01", 0.0, 4.5), ("vid01", 0.0, 4.5)) is True
    # 真正重叠（交集 1.5s）必须拦截
    assert dedup._overlaps(("vid01", 0.0, 4.5), ("vid01", 3.0, 7.5)) is True
    # 不同来源视频不重叠
    assert dedup._overlaps(("vid01", 0.0, 4.5), ("vid02", 0.0, 4.5)) is False


def test_tag_pool_capacity_and_64_videos_zero_conflict():
    places = ["新津", "成都", "四川"]
    pool = dedup._tag_pool(places)
    assert len(pool) >= 300

    # 连续模拟 16 批 × 4 条 = 64 条成片，每条补齐 5 个话题并做 check_specs
    history = {"records": [], "materials": []}
    for batch_idx in range(16):
        specs = []
        for v in range(4):
            n = batch_idx * 4 + v + 1
            base = 0x4e00 + n * 80
            specs.append({
                "title": "".join(chr(base + k) for k in range(16)),
                "copywriting": "".join(chr(base + 20 + k) for k in range(28)),
                "clauses": ["".join(chr(base + 50 + k) for k in range(24))],
                "hook_line1": "".join(chr(base + 16 + k) for k in range(4)) + "".join(chr(base + 74 + k) for k in range(4)),
                "topic": "#芋灵辉农业",
            })
        dedup.repair_topics(specs, history, places=places)
        conflicts = dedup.check_specs(specs, history)
        assert conflicts == []
        for s in specs:
            history["records"].append({
                "title": s["title"],
                "copywriting": s["copywriting"],
                "script": dedup.spec_script(s),
                "hook": dedup.spec_hook(s),
                "tags": dedup.parse_tags(s["topic"]),
                "origin": f"第{batch_idx + 1}批",
            })


def test_tag_pool_respects_place_isolation_for_other_cities():
    places = ["仪陇", "南充"]
    specs = [{"title": "南充仪陇桑园实勘", "copywriting": "南充仪陇桑园实勘文案测试内容", "clauses": ["南充仪陇实勘口播"],
              "hook_line1": "南充好地", "topic": "#成都农业 #青白江租地 #川西民宿 #芋灵辉农业"}]
    history = {"records": []}
    dedup.repair_topics(specs, history, places=places)
    tags = dedup.parse_tags(specs[0]["topic"])
    assert len(tags) == 5
    for t in tags:
        for bad in dedup.DEFAULT_PLACE_WORDS:
            assert bad not in t


def test_exclusion_prompt_covers_80_plus_records():
    records = [{"title": f"历史标题_{i:03d}", "copywriting": f"历史文案开头_{i:03d}", "hook": f"钩子_{i:03d}", "tags": [f"标签_{i:03d}"]}
               for i in range(90)]
    prompt = dedup.exclusion_prompt({"records": records})
    assert "历史标题_000" in prompt
    assert "历史标题_089" in prompt
    assert "历史文案开头_089" in prompt
    assert "历史文案开头_066" in prompt
