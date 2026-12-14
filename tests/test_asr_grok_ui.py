import unittest
from pathlib import Path


class AsrGrokUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).parents[1]
        cls.html = (root / "web/tabs/asr_video_workflow.html").read_text("utf-8")

    def test_pipeline_selector_is_in_always_visible_material_console(self):
        material_start = self.html.index('id="asrStepMaterial"')
        progress_start = self.html.index('id="asrStep3"', material_start)
        selector = self.html.index('id="asrAutoPipelinePanel"')
        self.assertLess(material_start, selector)
        self.assertLess(selector, progress_start)

    def test_pipeline_selector_is_not_hidden_in_old_advanced_details(self):
        self.assertNotIn("高级：自动化生成路径（旧流程，一般不用）", self.html)
        self.assertEqual(self.html.count('name="pipelineMode"'), 3)
        self.assertEqual(self.html.count('id="btnTriggerMedia"'), 1)

    def test_preview_labels_selected_grok_image(self):
        root = Path(__file__).parents[1]
        js = (root / "web/static/js/tabs/asr_video_workflow.js").read_text("utf-8")
        self.assertIn("AI优选图", js)


if __name__ == "__main__":
    unittest.main()
