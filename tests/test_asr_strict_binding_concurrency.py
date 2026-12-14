import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import api_matrix_publish as matrix


class AsrStrictBindingTests(unittest.TestCase):
    def _bundle(self, root, job_id="asrjob_test_123", episode=1, count=4):
        episode_root = root / job_id / f"video_{episode}"
        episode_root.mkdir(parents=True)
        paths = []
        for index in range(1, count + 1):
            path = episode_root / f"media_{index}.mp4"
            path.write_bytes(f"test-video-{episode}-{index}".encode())
            paths.append(str(path))
        return {
            "source_job_id": job_id,
            "source_video_index": episode,
            "source_bundle_id": f"{job_id}:video_{episode}",
            "material_source": "asr_grok_scene_bound",
            "material_align": "sentence_slot",
            "material_paths": paths,
            "material_slots": [
                {"slot_index": i, "media_index": i + 1, "path": path}
                for i, path in enumerate(paths)
            ],
        }

    def test_valid_episode_bundle_keeps_scene_order(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(matrix, "is_readable_media_path", return_value=True):
            root = Path(tmp)
            raw = self._bundle(root, episode=2)
            self.assertEqual(matrix._validate_asr_strict_binding(raw, 1, root), "")
            row = {"raw": raw, "material_tag": ""}
            selected = matrix._material_paths_for_row([], row, set(), count=1)
            self.assertEqual(selected, raw["material_paths"])

    def test_cross_episode_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(matrix, "is_readable_media_path", return_value=True):
            root = Path(tmp)
            raw = self._bundle(root, episode=1)
            other = self._bundle(root, episode=2)
            raw["material_paths"][1] = other["material_paths"][1]
            raw["material_slots"][1]["path"] = other["material_paths"][1]
            error = matrix._validate_asr_strict_binding(raw, 1, root)
            self.assertIn("越过本集目录", error)

    def test_strict_rows_do_not_require_global_material_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(matrix, "ASR_PIPELINE_OUTPUT_ROOT", Path(tmp)),
                mock.patch.object(matrix, "is_readable_media_path", return_value=True),
            ):
                raw = self._bundle(Path(tmp), episode=1)
                rows, items, error = matrix._validate_fast_mix_request(
                    [{"title": "第1集", "copywriting": "这是有效口播正文", "raw": raw}],
                    [],
                )
                self.assertEqual(error, "")
                self.assertEqual(items, [])
                self.assertEqual(rows[0]["raw"]["source_bundle_id"], "asrjob_test_123:video_1")

    def test_frontend_preserves_binding_through_handoff_and_generate(self):
        workspace = Path(__file__).resolve().parents[1]
        asr_js = (workspace / "web/static/js/tabs/asr_video_workflow.js").read_text(encoding="utf-8")
        mix_js = (workspace / "web/static/js/tabs/matrix_publish.js").read_text(encoding="utf-8")
        self.assertIn("material_source: 'asr_grok_scene_bound'", asr_js)
        self.assertIn("material_align: 'sentence_slot'", asr_js)
        self.assertIn("material_slots: materialPaths.map", asr_js)
        self.assertGreaterEqual(mix_js.count("JSON.parse(JSON.stringify(row.raw))"), 2)
        self.assertIn("!materials.length && !allRowsStrictlyBound", mix_js)

    def test_today_ai_overview_groups_grok_by_job_episode_and_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            doubao_root = root / "doubao"
            asr_root = root / "asr"
            video_dir = asr_root / "asrjob_today_123" / "video_2"
            video_dir.mkdir(parents=True)
            (video_dir / "scene_01_selected.jpg").write_bytes(b"selected-image")
            (video_dir / "media_1.mp4").write_bytes(b"selected-video")
            with (
                mock.patch.object(matrix, "register_media_path", side_effect=lambda path, kind="media": {
                    "success": True,
                    "url": f"/media/{Path(path).name}",
                }),
                mock.patch.object(matrix, "is_ai_material_written_off", return_value=False),
            ):
                result = matrix.list_ai_media_today(
                    date_value=time.strftime("%Y%m%d"),
                    doubao_root=doubao_root,
                    asr_root=asr_root,
                )
            self.assertTrue(result["success"])
            self.assertEqual(result["source_counts"]["grok_asr"], 2)
            grok_items = [item for item in result["items"] if item["source_type"] == "grok_asr"]
            self.assertEqual({item["type"] for item in grok_items}, {"image", "video"})
            self.assertTrue(all(item["strict_bound"] for item in grok_items))
            self.assertTrue(all(item["source_job_id"] == "asrjob_today_123" for item in grok_items))
            self.assertTrue(all(item["source_video_index"] == 2 for item in grok_items))
            self.assertTrue(all(item["scene_index"] == 1 for item in grok_items))
            self.assertTrue(all(item["source_bundle_id"] == "asrjob_today_123:video_2" for item in grok_items))

    def test_today_ai_overview_includes_daily_grok_videos(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily_dir = root / "csMVP" / "output" / "daily_grok" / "grok_video_1_153750"
            daily_dir.mkdir(parents=True)
            (daily_dir / "media_1.mp4").write_bytes(b"daily-grok-video-1")
            (daily_dir / "media_2.mp4").write_bytes(b"daily-grok-video-2")
            (daily_dir / "prompts.json").write_text("[]", encoding="utf-8")
            with (
                mock.patch.object(matrix.Path, "home", return_value=root),
                mock.patch.object(matrix, "register_media_path", side_effect=lambda path, kind="media": {
                    "success": True,
                    "url": f"/media/{Path(path).name}",
                }),
                mock.patch.object(matrix, "is_ai_material_written_off", return_value=False),
            ):
                result = matrix.list_ai_media_today(
                    date_value=time.strftime("%Y%m%d"),
                    doubao_root=root / "doubao",
                    asr_root=root / "asr",
                )
            self.assertTrue(result["success"])
            self.assertEqual(result["source_counts"]["grok_daily"], 2)
            daily_items = [item for item in result["items"] if item["source_type"] == "grok_daily"]
            self.assertEqual({item["name"] for item in daily_items}, {"media_1.mp4", "media_2.mp4"})
            self.assertTrue(all(item["type"] == "video" for item in daily_items))
            self.assertTrue(all(item["source_job_id"] == "grok_video_1_153750" for item in daily_items))

    def test_grok_overview_is_preview_only_not_generic_inventory(self):
        workspace = Path(__file__).resolve().parents[1]
        mix_js = (workspace / "web/static/js/tabs/matrix_publish.js").read_text(encoding="utf-8")
        self.assertIn("m.strict_bound", mix_js)
        self.assertIn("严格绑定", mix_js)
        self.assertIn("source_job_id", mix_js)
        self.assertIn("materialOverviewCardsHtml", mix_js)
        self.assertIn("不进入通用随机池", mix_js)
        self.assertIn("sources.grok_daily", mix_js)


class SafeMixQueueTests(unittest.TestCase):
    def test_jobs_run_fifo_without_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old_queue = matrix._MIX_JOB_QUEUE
            old_thread = matrix._MIX_WORKER_THREAD
            matrix._MIX_JOB_QUEUE = queue.Queue()
            matrix._MIX_WORKER_THREAD = None
            active = 0
            max_active = 0
            order = []
            lock = threading.Lock()

            def fake_generate_fast_mix(**kwargs):
                nonlocal active, max_active
                with lock:
                    active += 1
                    max_active = max(max_active, active)
                    order.append(kwargs["rows"][0]["title"])
                time.sleep(0.04)
                with lock:
                    active -= 1
                return {"success": True, "results": []}

            try:
                with (
                    mock.patch.object(matrix, "DATA_DIR", root / "data"),
                    mock.patch.object(matrix, "MIX_JOBS_FILE", root / "data/mix_jobs.json"),
                    mock.patch.object(matrix, "OUTPUT_ROOT", root / "output"),
                    mock.patch.object(matrix, "generate_fast_mix", side_effect=fake_generate_fast_mix),
                    mock.patch.object(matrix.api_video, "cleanup_video_generation_processes"),
                ):
                    ids = []
                    for title in ("第1集", "第2集", "第3集"):
                        result = matrix.create_fast_mix_job(rows=[{"title": title, "copywriting": "测试口播正文"}])
                        self.assertEqual(result["concurrency_mode"], "fifo_single_worker")
                        ids.append(result["job_id"])
                    deadline = time.time() + 3
                    while time.time() < deadline:
                        jobs = [matrix.get_fast_mix_job(job_id).get("job", {}) for job_id in ids]
                        if all(job.get("status") == "completed" for job in jobs):
                            break
                        time.sleep(0.02)
                    self.assertEqual(order, ["第1集", "第2集", "第3集"])
                    self.assertEqual(max_active, 1)
                    self.assertTrue(all(matrix.get_fast_mix_job(job_id)["job"]["status"] == "completed" for job_id in ids))
            finally:
                matrix._MIX_JOB_QUEUE = old_queue
                matrix._MIX_WORKER_THREAD = old_thread


if __name__ == "__main__":
    unittest.main()
