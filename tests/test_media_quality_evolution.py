import json
import tempfile
import unittest
from pathlib import Path

import api_daily_ops


class MediaQualityEvolutionTests(unittest.TestCase):
    def test_document_anchors_remove_people_and_hands(self):
        anchors = api_daily_ops._extract_visual_anchors_from_copy(
            "签合同前核对权属资料和退出条款。"
        )
        self.assertTrue(anchors)
        for item in anchors:
            self.assertIn("无人且无手部", item["anchor"])
            self.assertNotIn("手持", item["anchor"])

    def test_profile_learns_visual_failures_but_ignores_infrastructure(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "learning.jsonl"
            rows = [
                {"type": "negative", "source": "final_video_review", "reason": "人物畸形，手指粘连"},
                {"type": "negative", "reason": "合同页面出现乱码文字"},
                {"type": "negative", "reason": "InvalidSubscription 图片生成失败"},
            ]
            log.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8")
            profile = api_daily_ops._load_visual_evolution_profile([log])
        self.assertEqual(2, profile["negative_samples"])
        self.assertEqual(1, profile["counts"]["hand_anatomy"])
        self.assertEqual(1, profile["counts"]["human_anatomy"])
        self.assertEqual(1, profile["counts"]["text_gibberish"])

    def test_same_evolution_guard_enters_image_and_video_prompts(self):
        meta = {
            "anchors": [{
                "sentence": "核对合同",
                "anchor": "装订合同资料",
                "shot_type": "特写",
                "binding_terms": "合同",
                "key_number": "",
            }],
            "topic": "土地流转",
            "title": "土地流转",
            "geo_enable": "中国乡村农业现场",
            "geo_neg": "",
            "evolution_profile": {
                "top_risks": ["text_gibberish", "human_anatomy", "generic_scene"],
            },
        }
        image_prompt = api_daily_ops._build_variant_prompt(meta, 0)
        video_prompt = api_daily_ops._grok_text_video_prompt(meta, 0)
        self.assertIn("【历史质量进化约束】", image_prompt)
        self.assertIn("【历史质量进化约束】", video_prompt)
        self.assertIn("本镜不要求人物时禁止人物和手部", image_prompt)
        self.assertIn("本镜不要求人物时禁止人物和手部", video_prompt)


if __name__ == "__main__":
    unittest.main()
