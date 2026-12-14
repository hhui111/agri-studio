#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""短视频账号管理 P2 回归测试：真实自学习、自愈、复盘优化闭环。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agri_studio  # noqa: E402
import api_creator


def _post(client, payload):
    token = client.get('/api/write_token', headers={'Origin': 'http://127.0.0.1:8899'}).get_json()['token']
    body = {**payload, '_token': token}
    return client.post('/api', data=json.dumps(body), content_type='application/json', headers={'Origin': 'http://127.0.0.1:8899', 'X-Agri-Studio-Token': token})


class CreatorManagementP2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='creator-p2-test-'))
        self.learning_file = self.tmp / 'learning' / 'creator_learning.json'
        self.patcher = mock.patch.object(api_creator, 'CREATOR_LEARNING_FILE', self.learning_file, create=True)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_creator_data_contains_real_learning_self_heal_and_review_state(self):
        client = agri_studio.app.test_client()
        data = _post(client, {'action': 'creator_get_data'}).get_json()
        self.assertTrue(data['success'])
        for key in ['learning_summary', 'self_heal', 'review_optimization']:
            self.assertIn(key, data)
        self.assertIn('learned_topics', data['learning_summary'])
        self.assertIn('queued_repairs', data['self_heal'])
        self.assertIn('next_review_slots', data['review_optimization'])
        self.assertIn('evolution_loop', data['action_plan'])
        self.assertIn('self_heal_actions', data['action_plan'])

    def test_creator_review_writeback_persists_learning_and_scores_topic(self):
        client = agri_studio.app.test_client()
        payload = {
            'action': 'creator_review_writeback',
            'account_key': 'douyin_1',
            'topic': '土地流转避坑',
            'stage': '24h',
            'metrics': {'plays': 12000, 'likes': 480, 'comments': 66, 'shares': 42, 'follows': 31, 'profile_visits': 210},
            'content_structure': '强钩子开头→真实案例→避坑清单→私信转化',
            'decision': 'replicate',
        }
        res = _post(client, payload).get_json()
        self.assertTrue(res['success'])
        self.assertTrue(self.learning_file.exists())
        stored = json.loads(self.learning_file.read_text(encoding='utf-8'))
        self.assertGreaterEqual(len(stored.get('review_records', [])), 1)
        self.assertIn('土地流转避坑', stored.get('topic_scores', {}))
        self.assertGreater(stored['topic_scores']['土地流转避坑']['score'], 0)
        self.assertIn('douyin_1', stored.get('account_direction_memory', {}))
        self.assertGreaterEqual(len(stored.get('content_structure_templates', [])), 1)

    def test_creator_self_heal_plan_and_execute_are_real_and_persisted(self):
        client = agri_studio.app.test_client()
        plan = _post(client, {'action': 'creator_self_heal_plan'}).get_json()
        self.assertTrue(plan['success'])
        self.assertIn('repair_queue', plan)
        if plan['repair_queue']:
            first = plan['repair_queue'][0]
            for key in ['account_key', 'repair_type', 'reason', 'action', 'status']:
                self.assertIn(key, first)
        else:
            data = _post(client, {'action': 'creator_get_data'}).get_json()
            summary = data.get('health_summary') or {}
            self.assertEqual(summary.get('risk_accounts'), 0)
            self.assertEqual(summary.get('stale_accounts'), 0)

        executed = _post(client, {'action': 'creator_self_heal_execute', 'dry_run': True}).get_json()
        self.assertTrue(executed['success'])
        self.assertGreaterEqual(executed.get('planned_count', 0), len(plan['repair_queue']))
        self.assertTrue(self.learning_file.exists())
        stored = json.loads(self.learning_file.read_text(encoding='utf-8'))
        if plan['repair_queue']:
            self.assertGreaterEqual(len(stored.get('self_heal_runs', [])), 1)

    def test_creator_frontend_has_p2_evolution_panel(self):
        html = (ROOT / 'web/tabs/creator.html').read_text(encoding='utf-8')
        js = (ROOT / 'web/static/js/tabs/creator.js').read_text(encoding='utf-8')
        self.assertIn('creator-evolution-panel', html)
        # v10.34 UI 重构：原"自学习 · 自愈 · 复盘优化"主面板已并入"🧠 自学习 / 自愈预案"折叠
        self.assertIn('自学习', html)
        self.assertIn('自愈预案', html)
        self.assertIn('creatorRenderEvolutionPanel', js)
        self.assertIn('creatorSelfHealExecute', js)
        self.assertIn('creatorSubmitReviewWriteback', js)
        self.assertIn('learning_summary', js)
        self.assertIn('review_optimization', js)
        # 不再硬编码 cache-buster 字符串（v10.34 已被替换为 20260720_ops_assistant_simple）


if __name__ == '__main__':
    unittest.main(verbosity=2)
