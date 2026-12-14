#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""农技工作流 P0/P1 修复回归：安全、闭环、前端渲染。"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agri_studio  # noqa: E402


def _post(client, payload, origin='http://127.0.0.1:8899'):
    headers = {'Origin': origin} if origin is not None else {}
    return client.post('/api', data=json.dumps(payload), content_type='application/json', headers=headers)


class AgriWorkflowP1Tests(unittest.TestCase):
    def setUp(self):
        self.client = agri_studio.app.test_client()
        self.write_allowed_patcher = mock.patch('agri_studio._write_request_allowed', return_value=True)
        self.write_allowed_patcher.start()

    def tearDown(self):
        self.write_allowed_patcher.stop()

    @mock.patch('api_agri.gen_video_prompts', return_value=['视频提示词1', '视频提示词2', '视频提示词3'])
    @mock.patch('api_agri.gen_script', return_value={'hook': '开头', 'content': '农药使用需按标签执行，注意地区季节差异。', 'ending': '关注芋灵辉'})
    def test_gen_script_returns_structured_closed_loop_job(self, *_):
        data = _post(self.client, {'action': 'gen_script', 'topic': '大棚草莓病虫害防治'}).get_json()
        self.assertTrue(data['success'])
        for key in ['job_id', 'script_data', 'video_prompts', 'shot_list', 'content_audit', 'artifact_overview', 'publish_plan']:
            self.assertIn(key, data)
        self.assertRegex(data['job_id'], r'^job_\d{8,}$')
        self.assertEqual(data['content_audit']['level'], 'yellow')
        self.assertGreater(len(data['shot_list']), 0)

    def test_production_actions_reject_bad_origin(self):
        data = _post(self.client, {'action': 'gen_script', 'topic': '测试'}, origin='http://evil.example').get_json()
        self.assertFalse(data['success'])
        self.assertEqual(data.get('error_code'), 'AGRI_FORBIDDEN_ORIGIN')

    def test_remove_watermark_rejects_path_outside_job(self):
        agri_studio.current_job.clear()
        agri_studio.current_job.update({'job_id': 'job_1234567890'})
        data = _post(self.client, {'action': 'remove_watermark', 'job_id': 'job_1234567890', 'video_path': '/tmp/evil.mp4'}).get_json()
        self.assertFalse(data['success'])
        self.assertIn('路径不在当前农技任务目录内', data['error'])

    def test_frontend_contains_scoped_safe_p1_controls(self):
        html = (ROOT / 'web/tabs/agri.html').read_text(encoding='utf-8')
        agri_js = (ROOT / 'web/static/js/tabs/agri.js').read_text(encoding='utf-8')
        topic_js = (ROOT / 'web/static/js/tabs/topic.js').read_text(encoding='utf-8')
        self.assertIn('agriOpsBoard', html)
        self.assertIn('送入农技工作流', html)
        self.assertIn('setAgriPrimaryStep', agri_js)
        self.assertIn("#agriPrimaryWorkflow > .step", agri_js)
        self.assertIn('renderAgriOpsBoard', agri_js)
        self.assertIn('renderAgriCompliance', agri_js)
        self.assertIn('addEventListener', topic_js)
        self.assertNotIn("copySingleTopicPrompt(this, '${p.replace", topic_js)


if __name__ == '__main__':
    unittest.main(verbosity=2)
