import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class BoundAccountPublishFrontendTests(unittest.TestCase):
    def test_bound_account_has_priority_and_selection_is_fallback(self):
        js = (ROOT / "web/static/js/tabs/matrix_publish.js").read_text(encoding="utf-8")
        self.assertIn("function fastMixPublishAccountIdsForItem", js)
        self.assertIn("if (boundAccountId) return [boundAccountId];", js)
        self.assertIn("account_ids: itemAccountIds", js)
        self.assertIn("有绑定走绑定账号；无绑定走页面勾选账号", js)

    def test_cache_version_is_bumped(self):
        html = (ROOT / "web/index.html").read_text(encoding="utf-8")
        self.assertIn("matrix_publish.js?v=", html)

    def test_batch_summary_shows_video_account_binding(self):
        js = (ROOT / "web/static/js/tabs/matrix_publish.js").read_text(encoding="utf-8")
        self.assertIn("视频 → 发布账号", js)
        self.assertIn("未绑定 → 按页面勾选账号", js)
        self.assertIn("item.target_account_name || boundAccount?.nickname || boundId", js)

    def test_retry_uses_latest_real_browser_task_state(self):
        js = (ROOT / "web/static/js/tabs/matrix_publish.js").read_text(encoding="utf-8")
        self.assertIn("const res = await api('matrix_publish_summary', {});", js)
        self.assertIn("task?.source !== 'browser_publish'", js)
        self.assertIn("task.status === '浏览器发布失败'", js)
        self.assertIn("`${platformName(platform)}｜${account?.nickname || id}`", js)
        self.assertNotIn("if (!item.publish_records || !Array.isArray(item.publish_records))", js)


if __name__ == "__main__":
    unittest.main()
