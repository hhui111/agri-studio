#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""短视频账号管理 P1 回归测试：响应瘦身、本地路径清零、运营动作闭环。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import agri_studio  # noqa: E402


def _post(client, payload):
    token = client.get('/api/write_token', headers={'Origin': 'http://127.0.0.1:8899'}).get_json()['token']
    body = {**payload, '_token': token}
    return client.post('/api', data=json.dumps(body), content_type='application/json', headers={'Origin': 'http://127.0.0.1:8899', 'X-Agri-Studio-Token': token})


class CreatorManagementP1Tests(unittest.TestCase):
    def test_creator_data_is_compact_and_does_not_leak_local_paths(self):
        client = agri_studio.app.test_client()
        res = _post(client, {'action': 'creator_get_data'})
        data = res.get_json()
        self.assertTrue(data['success'])
        payload = json.dumps(data, ensure_ascii=False)
        self.assertLess(len(payload.encode('utf-8')), 250_000, 'creator_get_data 响应过大，会拖慢页面首屏渲染')
        self.assertNotIn('/Users/', payload, '公开 API 响应不得泄露本地绝对路径')
        self.assertNotIn('chrome-profiles', payload)
        self.assertNotIn('/image?path=', payload)

    def test_creator_data_returns_action_plan_for_operational_closure(self):
        client = agri_studio.app.test_client()
        data = _post(client, {'action': 'creator_get_data'}).get_json()
        self.assertTrue(data['success'])
        self.assertIn('action_plan', data)
        plan = data['action_plan']
        self.assertIn('immediate_actions', plan)
        self.assertIn('topic_pool', plan)
        self.assertIn('publish_review_loop', plan)
        self.assertIsInstance(plan['immediate_actions'], list)
        self.assertGreater(len(plan['topic_pool']), 0)
        self.assertGreater(len(plan['publish_review_loop']), 0)
        if plan['immediate_actions']:
            first = plan['immediate_actions'][0]
            for key in ['priority', 'account_key', 'action_type', 'reason', 'cta', 'button_action']:
                self.assertIn(key, first)
            self.assertIn(first['button_action'], ['sync_account', 'inspect_login', 'content_plan', 'publish_review'])
        else:
            summary = data.get('health_summary') or {}
            self.assertEqual(summary.get('risk_accounts'), 0)
            self.assertEqual(summary.get('stale_accounts'), 0)

    def test_creator_frontend_has_action_plan_panel(self):
        html = (ROOT / 'web/tabs/creator.html').read_text(encoding='utf-8')
        js = (ROOT / 'web/static/js/tabs/creator.js').read_text(encoding='utf-8')
        self.assertIn('creator-action-plan', html)
        # v10.34 UI 重构：原"今日运营作战区"已并入"🚨 作战闭环"折叠面板
        self.assertIn('作战闭环', html)
        self.assertIn('creatorRenderActionPlan', js)
        self.assertIn('账号重同步队列', js)
        self.assertIn('爆款选题与内容生产', js)
        self.assertIn('矩阵发布排期', js)
        self.assertIn('发布后复盘回写', js)
        self.assertIn("switchTab?.('hotspot-collection')", js)
        self.assertIn("switchTab?.('ai-fast-mix')", js)
        self.assertIn('action_plan', js)


if __name__ == '__main__':
    unittest.main(verbosity=2)
