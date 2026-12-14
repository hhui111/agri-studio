import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

import api_matrix_publish


class PublishedMp4RetentionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pub_mp4_"))
        self.tasks_file = self.tmp / "publish_tasks.json"
        self.jobs_file = self.tmp / "mix_jobs.json"
        self.tasks_file.write_text("[]", encoding="utf-8")
        self.jobs_file.write_text("{}", encoding="utf-8")
        self.orig_tasks = api_matrix_publish.TASKS_FILE
        self.orig_jobs = api_matrix_publish.MIX_JOBS_FILE
        api_matrix_publish.TASKS_FILE = self.tasks_file
        api_matrix_publish.MIX_JOBS_FILE = self.jobs_file
        self.now = datetime(2026, 10, 17, 12, 0, 0)

    def tearDown(self):
        api_matrix_publish.TASKS_FILE = self.orig_tasks
        api_matrix_publish.MIX_JOBS_FILE = self.orig_jobs
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_tasks(self, tasks):
        self.tasks_file.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")

    def _mp4(self, name, payload=b"video-bytes"):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        return path

    def test_keeps_one_copy_then_drops_mp4_after_three_days(self):
        payload = b"same-published-video"
        canonical = self._mp4("mix/final.mp4", payload)
        extra = self._mp4("library/final.mp4", payload)
        old = (self.now - timedelta(days=4)).strftime("%Y-%m-%d %H:%M:%S")
        self._write_tasks([
            {
                "id": "dy",
                "status": "已发布",
                "title": "租地三条",
                "copywriting": "文案还在",
                "platform": "douyin",
                "video_path": str(canonical),
                "publish_url": "https://www.douyin.com/video/1",
                "video_id": "1",
                "updated_at": old,
            },
            {
                "id": "wx",
                "status": "已手动发布",
                "title": "租地三条",
                "platform": "wechat",
                "video_path": str(canonical),
                "publish_url": "https://channels.weixin.qq.com/platform/post/list",
                "video_id": "export/abc",
                "updated_at": old,
            },
        ])
        api_matrix_publish.MIX_JOBS_FILE.write_text(json.dumps({
            "job1": {"result": {"results": [{
                "title": "租地三条",
                "video_path": str(canonical),
                "copywriting": "文案还在",
            }]}}
        }, ensure_ascii=False), encoding="utf-8")

        result = api_matrix_publish.purge_published_local_mp4(
            retention_days=3, dry_run=False, allowed_roots=[self.tmp], now=self.now,
        )

        self.assertEqual(result["removed_count"], 1)
        self.assertFalse(canonical.exists())
        self.assertFalse(extra.exists())
        tasks = json.loads(self.tasks_file.read_text(encoding="utf-8"))
        self.assertTrue(all(task["local_mp4_removed"] for task in tasks))
        self.assertEqual(tasks[0]["title"], "租地三条")
        self.assertEqual(tasks[0]["copywriting"], "文案还在")
        self.assertEqual(tasks[0]["publish_url"], "https://www.douyin.com/video/1")
        self.assertEqual(tasks[0]["video_id"], "1")
        job = json.loads(self.jobs_file.read_text(encoding="utf-8"))
        row = job["job1"]["result"]["results"][0]
        self.assertTrue(row["local_mp4_removed"])
        self.assertEqual(row["copywriting"], "文案还在")
        self.assertTrue(row["video_path"])

    def test_recent_publish_drops_duplicate_and_keeps_canonical(self):
        payload = b"recent-video"
        canonical = self._mp4("mix/recent.mp4", payload)
        extra = self._mp4("library/recent.mp4", payload)
        recent = (self.now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        self._write_tasks([{
            "id": "dy",
            "status": "已发布",
            "title": "还在三天内",
            "video_path": str(canonical),
            "publish_url": "https://www.douyin.com/video/2",
            "video_id": "2",
            "updated_at": recent,
        }])

        result = api_matrix_publish.purge_published_local_mp4(
            retention_days=3, dry_run=False, allowed_roots=[self.tmp], now=self.now,
        )

        self.assertEqual(result["removed_count"], 0)
        self.assertEqual(result["deduped_count"], 1)
        self.assertTrue(canonical.exists())
        self.assertFalse(extra.exists())
        tasks = json.loads(self.tasks_file.read_text(encoding="utf-8"))
        self.assertNotIn("local_mp4_removed", tasks[0])

    def test_pending_or_unlinked_publish_keeps_file(self):
        pending = self._mp4("mix/pending.mp4", b"pending")
        scheduled = self._mp4("mix/scheduled.mp4", b"scheduled")
        nolink = self._mp4("mix/nolink.mp4", b"nolink")
        old = (self.now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
        self._write_tasks([
            {"id": "1", "status": "已发布", "title": "a", "video_path": str(pending), "publish_url": "https://v", "video_id": "9", "updated_at": old},
            {"id": "2", "status": "待发布", "title": "a", "video_path": str(pending), "updated_at": old},
            {"id": "3", "status": "平台定时发布中", "title": "b", "video_path": str(scheduled), "publish_url": "https://v", "video_id": "8", "updated_at": old},
            {"id": "4", "status": "已发布", "title": "c", "video_path": str(nolink), "updated_at": old},
        ])

        result = api_matrix_publish.purge_published_local_mp4(
            retention_days=3, dry_run=False, allowed_roots=[self.tmp], now=self.now,
        )

        self.assertEqual(result["removed_count"], 0)
        self.assertTrue(pending.exists())
        self.assertTrue(scheduled.exists())
        self.assertTrue(nolink.exists())

    def test_same_name_and_size_does_not_delete_another_videos_file(self):
        payload = b"same-bytes-different-video"
        published = self._mp4("mix/clip.mp4", payload)
        pending = self._mp4("library/clip.mp4", payload)
        fresh = self._mp4("new/clip.mp4", payload)
        old = (self.now - timedelta(days=4)).strftime("%Y-%m-%d %H:%M:%S")
        recent = (self.now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        self._write_tasks([
            {
                "id": "old",
                "status": "已发布",
                "title": "旧片",
                "video_path": str(published),
                "publish_url": "https://www.douyin.com/video/3",
                "video_id": "3",
                "updated_at": old,
            },
            {
                "id": "pending",
                "status": "待发布",
                "title": "还没发",
                "video_path": str(pending),
                "updated_at": old,
            },
            {
                "id": "fresh",
                "status": "已发布",
                "title": "三天内",
                "video_path": str(fresh),
                "publish_url": "https://www.douyin.com/video/4",
                "video_id": "4",
                "updated_at": recent,
            },
        ])

        result = api_matrix_publish.purge_published_local_mp4(
            retention_days=3, dry_run=False, allowed_roots=[self.tmp], now=self.now,
        )

        self.assertEqual(result["removed_count"], 1)
        self.assertFalse(published.exists())
        self.assertTrue(pending.exists())
        self.assertTrue(fresh.exists())
        self.assertEqual(result["deduped_count"], 0)


if __name__ == "__main__":
    unittest.main()
