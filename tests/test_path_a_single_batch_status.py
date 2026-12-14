"""路径A 单条批次（成交片/场景混剪）轮询状态回归测试。

只用临时目录与打桩，不写线上台账、不合成、不发布。
运行：/opt/miniconda3/bin/python -m pytest tests/test_path_a_single_batch_status.py -q
"""
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import api_matrix_publish  # noqa: E402
import real_shot_promo_engine as engine  # noqa: E402

YLH = "YLHTD2026091801"
# 当前批次（batch_03 六七号净地）第 8 轮压片的成片名；R05 是磁盘上的历史旧片（整园出租那批）
CUR_NAME = f"{YLH}_成交03_6号7号净地_R08.mp4"
OLD_NAMES = [
    f"{YLH}_抖音推广0{i}_整园出租_R05.mp4" for i in range(1, 5)
]


def _cur_spec():
    return {
        "id": "promo_03",
        "filename": CUR_NAME,
        "matrix_doc_filename": CUR_NAME,
        "dedup_run_id": "ylhtd2026091801_r08_test",
        "dedup_run_no": 8,
    }


def _old_items():
    return [{"video_path": f"/tmp/{name}", "title": f"旧片{i}"} for i, name in enumerate(OLD_NAMES, 1)]


def test_current_run_all_landed_ignores_old_batch_files():
    specs = [_cur_spec()]
    # 磁盘上只有 R05 旧片：不能算当前批次已落盘
    assert engine._current_run_all_landed(_old_items(), specs) is False
    # 当前批次 R08 落盘：算完成
    landed = [{"video_path": f"/tmp/{CUR_NAME}"}]
    assert engine._current_run_all_landed(landed, specs) is True
    # 没有带批次名的具体文件名时一律保守判否
    assert engine._current_run_all_landed(landed, [{"title": "无文件名"}]) is False


def test_scan_uses_active_single_spec_and_never_falls_back_to_theme_specs(tmp_path, monkeypatch):
    """specs 只有 1 条时必须按活跃任务 specs 扫描，绝不退回按主题重算 4 条去扫旧片。"""
    asset = tmp_path / f"{YLH}_新津梨花溪"
    asset.mkdir()
    monkeypatch.setattr(engine, "AGRI_ASSET_ROOT", tmp_path)
    monkeypatch.setattr(engine, "MATRIX_VIDEO_DIR", tmp_path / "videos")
    monkeypatch.setattr(engine, "MATRIX_COVER_DIR", tmp_path / "covers")
    def _empty_read(path, default=None, **_k):
        return default if default is not None else {}

    monkeypatch.setattr(api_matrix_publish, "_read_json", _empty_read)
    monkeypatch.setattr(engine, "_pick_promo_file", lambda *_a, **_k: None)

    def boom(*_a, **_k):
        raise AssertionError("活跃批次已有 specs 时不得回退按主题重算规格")

    monkeypatch.setattr(engine, "get_promo_specs", boom)
    with engine._ACTIVE_PROMO_LOCK:
        monkeypatch.setitem(engine._ACTIVE_PROMO_STATE, "specs", [_cur_spec()])
    # 只按 R08 精确文件名找片，找不到就返回空，不会命中 R05 旧片
    assert engine._scan_completed_promo_results(YLH, "batch_03") == []


def test_status_stays_running_while_worker_alive_even_if_old_files_scanned(monkeypatch):
    """worker 还活着且当前批次成片没落盘时，即使扫到 4 条旧片也必须保持 running。"""
    monkeypatch.setattr(engine, "_load_promo_state", lambda: None)
    monkeypatch.setattr(engine, "_save_promo_state", lambda: None)
    monkeypatch.setattr(engine, "_promo_worker_alive", lambda: True)
    monkeypatch.setattr(engine, "_scan_completed_promo_results", lambda *_a, **_k: _old_items())
    with engine._ACTIVE_PROMO_LOCK:
        engine._ACTIVE_PROMO_STATE.clear()
        engine._ACTIVE_PROMO_STATE.update({
            "status": "running",
            "ylh_id": YLH,
            "theme": "batch_03",
            "progress": 35,
            "specs": [_cur_spec()],
            "results": [],
        })
    st = engine.get_real_shot_promo_status()
    assert st["status"] == "running"
    assert st.get("progress") != 100


def test_status_completes_once_current_batch_video_lands(monkeypatch):
    """当前批次成片真实落盘后，才允许闭环 completed，且条数按实际批次条数算。"""
    monkeypatch.setattr(engine, "_load_promo_state", lambda: None)
    monkeypatch.setattr(engine, "_save_promo_state", lambda: None)
    monkeypatch.setattr(engine, "_promo_worker_alive", lambda: True)
    monkeypatch.setattr(engine, "_scan_completed_promo_results", lambda *_a, **_k: [{"video_path": f"/tmp/{CUR_NAME}"}])
    with engine._ACTIVE_PROMO_LOCK:
        engine._ACTIVE_PROMO_STATE.clear()
        engine._ACTIVE_PROMO_STATE.update({
            "status": "running",
            "ylh_id": YLH,
            "theme": "batch_03",
            "progress": 60,
            "specs": [_cur_spec()],
            "results": [],
        })
    st = engine.get_real_shot_promo_status()
    assert st["status"] == "completed"
    assert st["progress"] == 100
    assert "1 条" in st["message"]
