# -*- coding: utf-8 -*-
"""文稿路径集中配置的回归测试：路径值不能变，文件夹不能改名，成片只进 AM。"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

STUDIO_DIR = Path(__file__).resolve().parents[1]
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))

import storage_paths as sp  # noqa: E402


@pytest.mark.skipif(bool(os.environ.get("AGRI_DOCUMENTS_ROOT")), reason="根目录被覆盖")
def test_values_match_the_folders_every_ledger_already_records():
    docs = Path.home() / "Documents"
    assert sp.DOCUMENTS_ROOT == docs
    assert sp.RESOURCE_ASSET_ROOT == docs / "农业产业资源管理（Agri Resource）/01_产业资源资产库"
    assert sp.MATRIX_VIDEO_DIR == docs / "账号管理与视频分发（Agri Matrix）/04_成片与矩阵发布/03_成品视频库"
    assert sp.MATRIX_COVER_DIR == docs / "账号管理与视频分发（Agri Matrix）/04_成片与矩阵发布/04_成片专属封面库"
    assert sp.STOCK_RESERVE_DIR == docs / "账号管理与视频分发（Agri Matrix）/03_分镜与素材资产/三大素材库专区/04_未用高质储备资产库"
    assert sp.SHORT_DRAMA_HANDOVER == docs / "产业短剧平台（Short Drama）/03_运营交接与发布箱 (Handover_To_Matrix)"
    assert sp.SOCIAL_PATROL_DIR == docs / "外贸经营管理（Lao W）/08_自动化/social_patrol"


def test_env_override_moves_every_path(tmp_path):
    code = "import storage_paths as s; print(s.DOCUMENTS_ROOT); print(s.MATRIX_VIDEO_DIR)"
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=STUDIO_DIR,
        env={**os.environ, "AGRI_DOCUMENTS_ROOT": str(tmp_path)},
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert out[0] == str(tmp_path)
    assert out[1].startswith(str(tmp_path))


def test_pick_promo_file_prefers_exact_name_then_first_directory(tmp_path):
    import real_shot_promo_engine as engine

    am = tmp_path / "am"
    ar = tmp_path / "ar"
    am.mkdir()
    ar.mkdir()
    (am / "YLH1_抖音推广01_旧标题.mp4").write_bytes(b"x" * 10)
    (ar / "YLH1_抖音推广01_新标题.mp4").write_bytes(b"x" * 10)

    # 精确文件名优先，即使它只在旧目录
    found = engine._pick_promo_file([am, ar], ["YLH1_抖音推广01_新标题.mp4"], ["*YLH1*推广01*.mp4"])
    assert found == ar / "YLH1_抖音推广01_新标题.mp4"
    # 没有精确名时按目录顺序，AM 优先
    found = engine._pick_promo_file([am, ar], ["不存在.mp4"], ["*YLH1*推广01*.mp4"])
    assert found == am / "YLH1_抖音推广01_旧标题.mp4"
    # 太小的文件不算
    assert engine._pick_promo_file([am, ar], ["YLH1_抖音推广01_新标题.mp4"], ["*YLH1*推广01*.mp4"], min_bytes=1024) is None
    # 别的资源编号不会被匹配到
    assert engine._pick_promo_file([am, ar], [], ["*YLH2*推广01*.mp4"]) is None


def test_render_never_writes_finished_films_into_ar():
    source = (STUDIO_DIR / "real_shot_promo_engine.py").read_text(encoding="utf-8")
    start = source.index("def render_single_promo(")
    end = source.index("def format_single_promo_item(")
    body = source[start:end]
    assert "asset_out_dir" not in body
    assert "04_混剪成片与发布记录" not in body
    assert '"video_path": str(final_matrix_mp4)' in body
    assert '"cover_path": str(final_matrix_cover)' in body


LIVE_MODULES = [
    "agri_studio.py", "api_matrix_publish.py", "stock_materials.py", "real_shot_promo_engine.py",
    "api_foreign_trade.py", "api_commercial_engine.py", "api_resource_management.py", "agri_cron.py",
    "knowledge_video_builder.py", "api_short_drama.py", "engine_ai_takeoff.py", "api_drawing_estimator.py",
    "api_drawing_estimator_dispatch.py", "api_browser_publish.py",
]


@pytest.mark.parametrize("name", LIVE_MODULES)
def test_migrated_modules_have_no_hardcoded_bot_root_constant(name):
    """旧版外贸目录等只读兜底允许保留，但 Path("/Users/.../Documents/机器人文件夹") 这种写死的根目录不能回来。"""
    source = (STUDIO_DIR / name).read_text(encoding="utf-8")
    assert 'Path("/path/to/home/Documents")' not in source
    for folder in (sp.MATRIX_FOLDER, sp.SHORT_DRAMA_FOLDER, sp.LABOR_FOLDER):
        assert f'Path("/path/to/home/Documents/{folder}' not in source


def test_history_link_can_point_at_the_film_in_am(tmp_path, monkeypatch):
    import api_foreign_trade as ft

    ar = tmp_path / "ar"
    am = tmp_path / "am"
    (ar / "04").mkdir(parents=True)
    (am / "03").mkdir(parents=True)
    (am / "03" / "film.mp4").write_bytes(b"x")
    monkeypatch.setitem(ft._CROSS_BOT_EVIDENCE_ROOTS, "matrix-officer", am)

    links = [
        {"url": "/ops-evidence/matrix-officer/03/film.mp4"},
        {"url": "/ops-evidence/matrix-officer/03/gone.mp4"},
    ]
    found, gone = ft.normalize_history_links("resource-officer", ar, links)
    assert found["url"] == "/ops-evidence/matrix-officer/03/film.mp4"
    assert not found.get("missing")
    assert gone.get("missing") is True
