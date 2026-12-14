"""路径A成片删除/核销联动测试。全部用临时文件，不读写线上台账、不连平台。"""
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent)]

import api_matrix_publish as amp  # noqa: E402
import real_shot_promo_engine as eng  # noqa: E402
import real_shot_dedup  # noqa: E402

YLH = "YLHTD2026000009"
TITLE = "测试删除联动专用标题甲乙丙丁戊"


@pytest.fixture
def env(tmp_path):
    data = tmp_path / "data" / "matrix_publish"
    data.mkdir(parents=True)
    vdir = tmp_path / "a" / "b" / "c" / "d" / "成品视频库"
    vdir.mkdir(parents=True)
    video = vdir / f"{YLH}_抖音推广01_R01.mp4"
    video.write_bytes(b"v" * 10)
    other = vdir / f"{YLH}_抖音推广02_R01.mp4"
    other.write_bytes(b"v" * 10)
    files = {
        "tasks": data / "publish_tasks.json",
        "jobs": data / "mix_jobs.json",
        "reg": data / "media_registry.json",
        "writeoff": data / "real_shot_written_off_materials.json",
        "state": data / "state.json",
    }
    job_id = f"job_{YLH.lower()}_douyin4_latest"

    def row(vp, title):
        return {"video_path": str(vp), "title": title, "copywriting": "文案", "selected_materials": ["/x/素材1.jpg"]}

    files["jobs"].write_text(json.dumps({
        job_id: {"id": job_id, "status": "completed", "params": {"rows": [row(video, TITLE), row(other, "另一条")]},
                 "result": {"results": [row(video, TITLE), row(other, "另一条")]}},
        "job_solo": {"id": "job_solo", "status": "completed", "params": {"rows": [row(video, TITLE)]},
                     "result": {"results": [row(video, TITLE)]}},
    }, ensure_ascii=False))
    files["tasks"].write_text(json.dumps([
        {"id": "t1", "video_path": str(video), "title": TITLE, "status": "待发布"},
        {"id": "t2", "video_path": str(other), "title": "另一条", "status": "待核销"},
    ], ensure_ascii=False))
    files["reg"].write_text("{}")
    entry = {"path": "/x/素材1.jpg", "filename": "素材1.jpg", "ylh_id": YLH, "promo_title": TITLE}
    files["writeoff"].write_text(json.dumps({"items": {"素材1.jpg": entry, "/x/素材1.jpg": entry,
                                                       "素材2.jpg": {**entry, "promo_title": "另一条"}}}, ensure_ascii=False))
    files["state"].write_text(json.dumps({"results": [{"video_path": str(video)}, {"video_path": str(other)}]}))

    real_forget = eng.forget_deleted_promo

    def forget(vp, title="", keep_writeoff=False):
        return real_forget(vp, title, keep_writeoff, writeoff_file=files["writeoff"], state_file=files["state"])

    with patch.object(amp, "DATA_DIR", tmp_path), \
         patch.object(amp, "TASKS_FILE", files["tasks"]), \
         patch.object(amp, "MIX_JOBS_FILE", files["jobs"]), \
         patch.object(amp, "MEDIA_REGISTRY_FILE", files["reg"]), \
         patch.object(amp, "compact_reschedule_pending_tasks", lambda persist=True: {}), \
         patch.object(real_shot_dedup, "release_video", lambda vp: False), \
         patch.object(eng, "forget_deleted_promo", forget), \
         patch.object(eng, "REAL_SHOT_WRITTEN_OFF_FILE", files["writeoff"]):
        yield {"files": files, "video": video, "other": other, "job_id": job_id}


def _load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def test_delete_forgets_everything_of_unpublished_video(env):
    f = env["files"]
    res = amp.delete_video_and_artifacts(video_path=str(env["video"]), title=TITLE)
    assert res["success"]
    assert not env["video"].exists() and env["other"].exists()
    tasks = _load(f["tasks"])
    assert [t["id"] for t in tasks] == ["t2"]
    jobs = _load(f["jobs"])
    assert "job_solo" not in jobs  # 整批删光，空壳不留
    job = jobs[env["job_id"]]
    assert [r["title"] for r in job["result"]["results"]] == ["另一条"]
    assert [r["title"] for r in job["params"]["rows"]] == ["另一条"]  # 查重不会再读到删掉的标题
    items = _load(f["writeoff"])["items"]
    assert set(items) == {"素材2.jpg"}  # 只清这条片子的核销记录
    assert [r["video_path"] for r in _load(f["state"])["results"]] == [str(env["other"])]


def test_delete_keeps_writeoff_when_video_was_published(env):
    f = env["files"]
    tasks = _load(f["tasks"])
    tasks[0]["status"] = "已发布"
    f["tasks"].write_text(json.dumps(tasks, ensure_ascii=False))
    assert amp.delete_video_and_artifacts(video_path=str(env["video"]), title=TITLE)["success"]
    assert "素材1.jpg" in _load(f["writeoff"])["items"]  # 发布过的素材仍算用过


def test_confirm_does_not_reset_published_tasks(env):
    f = env["files"]
    tasks = _load(f["tasks"])
    tasks[0]["status"] = "已发布"
    tasks.append({"id": "t3", "video_path": str(env["video"]), "title": TITLE, "status": "待核销"})
    f["tasks"].write_text(json.dumps(tasks, ensure_ascii=False))
    with patch.object(eng, "record_real_shot_materials_writeoff", lambda *a, **k: True), \
         patch.object(eng, "_save_promo_state", lambda: None):
        eng.confirm_real_shot_promo_qualified(job_id=env["job_id"], video_path=str(env["video"]), ylh_id=YLH)
    status = {t["id"]: t["status"] for t in _load(f["tasks"])}
    assert status["t1"] == "已发布"
    assert status["t3"] == "待发布"
