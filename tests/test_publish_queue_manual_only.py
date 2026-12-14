import tempfile
import unittest
from pathlib import Path
from unittest import mock

import api_matrix_publish


class PublishQueueManualOnlyTests(unittest.TestCase):
    def test_task_creation_does_not_require_open_platform_or_publish_time(self):
        rows = [{"title": "测试", "copywriting": "这是足够长度的测试文案", "topic": ""}]
        items = [{"path": __file__, "selected": True, "type": "video"}]
        accounts = [{"id": "acc-1", "nickname": "账号1", "publish_auth_status": "未授权"}]
        with mock.patch.object(api_matrix_publish, "_normalize_fast_mix_rows", return_value=(rows, "")), \
             mock.patch.object(api_matrix_publish, "_valid_material_items", return_value=items), \
             mock.patch.object(api_matrix_publish, "_material_paths_for_row", return_value=[__file__]), \
             mock.patch.object(api_matrix_publish, "_read_json", return_value=accounts):
            normalized, _, error = api_matrix_publish._validate_fast_mix_request(
                rows, items, schedule=True, account_ids=["acc-1"], publish_time=""
            )
        self.assertTrue(normalized)
        self.assertEqual("", error)

    def test_created_task_is_manual_browser_queue_only(self):
        with tempfile.TemporaryDirectory() as td:
            tasks_file = Path(td) / "tasks.json"
            video = Path(td) / "video.mp4"
            video.write_bytes(b"video")
            accounts = [{"id": "acc-1", "nickname": "账号1", "platform": "douyin"}]
            media = {"success": True, "media_id": "media-1"}
            with mock.patch.object(api_matrix_publish, "TASKS_FILE", tasks_file), \
                 mock.patch.object(api_matrix_publish, "_read_json", side_effect=[accounts, []]), \
                 mock.patch.object(api_matrix_publish, "resolve_media_id", return_value=video):
                result = api_matrix_publish.create_publish_tasks(
                    ["acc-1"], {"media_id": "media-1", "title": "标题"}, ""
                )
        task = result["tasks"][0]
        self.assertFalse(task["auto_execute"])
        self.assertEqual("manual_browser", task["execution_mode"])
        self.assertEqual("待发布", task["status"])

    def test_due_scheduler_never_executes_manual_queue_task(self):
        tasks = [{
            "id": "pub-1", "status": "待发布", "auto_execute": False,
            "execution_mode": "manual_browser", "publish_time": "2000-01-01 00:00:00",
        }]
        with mock.patch.object(api_matrix_publish, "_read_json", side_effect=[[], tasks]), \
             mock.patch.object(api_matrix_publish, "_write_json"), \
             mock.patch.object(api_matrix_publish, "_publish_task") as publish:
            api_matrix_publish.run_due_publish_tasks(force=True)
        publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
