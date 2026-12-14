import json
import unittest
from unittest.mock import patch

import api_agri


def _video():
    return {
        "id": 1,
        "title": "土地合同怎么核验",
        "voiceover_text": "签合同前先核对权属和用途，再到村委或乡镇主管部门确认台账，避免只听口头承诺。",
        "hashtags": ["#土地流转"],
    }


class AsrVerificationTests(unittest.TestCase):
    def test_verify_asr_scripts_requests_json_mode(self):
        calls = []

        def fake_llm(prompt, clean=True, max_tokens=None, json_mode=False):
            calls.append(json_mode)
            return json.dumps({
                "verdict": "pass",
                "score": 92,
                "issues": [],
                "evidence": "表述包含核验动作。",
                "revised_voiceover": _video()["voiceover_text"],
            }, ensure_ascii=False)

        with patch.object(api_agri, "call_llm", side_effect=fake_llm):
            result = api_agri.verify_asr_scripts([_video()], skip_learning=True)

        self.assertEqual(result[0]["verdict"], "pass")
        self.assertEqual(result[0]["revised_voiceover"], _video()["voiceover_text"])
        self.assertEqual(calls, [True])

    def test_verify_drops_revised_voiceover_that_adds_facts(self):
        def fake_llm(prompt, clean=True, max_tokens=None, json_mode=False):
            return json.dumps({
                "verdict": "reject",
                "score": 40,
                "issues": ["数字无出处"],
                "evidence": "",
                "revised_voiceover": "这块地38亩，电话13800138000，按第十七条补贴1200元。签合同前先核对权属。",
            }, ensure_ascii=False)

        with patch.object(api_agri, "call_llm", side_effect=fake_llm):
            result = api_agri.verify_asr_scripts([_video()], skip_learning=True)

        self.assertEqual(result[0]["verdict"], "reject")
        self.assertEqual(result[0]["revised_voiceover"], "")


    def test_verify_asr_scripts_distinguishes_empty_model_response(self):
        with patch.object(api_agri, "call_llm", return_value=None):
            result = api_agri.verify_asr_scripts([_video()], skip_learning=True)

        self.assertEqual(result[0]["verdict"], "reject")
        self.assertEqual(result[0]["revised_voiceover"], "")
        self.assertTrue(result[0]["model_unavailable"])
        self.assertEqual(result[0]["issues"], ["审证模型调用失败或返回空内容，请重试或人工复核"])

    def test_verify_asr_scripts_extracts_json_from_wrapped_response(self):
        payload = json.dumps({
            "verdict": "pass",
            "score": 90,
            "issues": [],
            "evidence": "有明确核验路径。",
            "revised_voiceover": _video()["voiceover_text"],
        }, ensure_ascii=False)
        with patch.object(api_agri, "call_llm", return_value=f"审核结果如下：\n```json\n{payload}\n```"):
            result = api_agri.verify_asr_scripts([_video()], skip_learning=True)

        self.assertEqual(result[0]["verdict"], "pass")


    def test_generate_pipeline_stops_verification_after_pass(self):
        verify_calls = []

        def fake_llm(prompt, clean=True, max_tokens=None, json_mode=False):
            if "原始ASR文本" in prompt:
                return json.dumps({"videos": [_video()]}, ensure_ascii=False)
            return "{}"

        def fake_verify(videos, skip_learning=False):
            verify_calls.append([dict(item) for item in videos])
            return [{
                "id": 1,
                "verdict": "pass",
                "score": 92,
                "issues": [],
                "evidence": "表述包含核验动作。",
                "revised_voiceover": videos[0]["voiceover_text"],
            }]

        with patch.object(api_agri, "call_llm", side_effect=fake_llm), \
             patch.object(api_agri, "verify_asr_scripts", side_effect=fake_verify):
            result = api_agri.generate_asr_pipeline_prompts("土地合同核验", video_count=1)

        self.assertTrue(result["success"])
        self.assertEqual(len(verify_calls), 1)
        self.assertEqual(result["data"]["internal_verification_rounds"], 1)


if __name__ == "__main__":
    unittest.main()
