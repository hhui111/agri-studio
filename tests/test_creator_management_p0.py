#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""短视频账号管理 P0 回归测试：白名单、任务锁、日志分流、media_id、安全渲染静态门。"""
import json
import os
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


class CreatorManagementP0Tests(unittest.TestCase):
    def test_creator_rejects_invalid_platform_and_account_without_launching(self):
        client = agri_studio.app.test_client()
        res = _post(client, {'action': 'creator_scrape_account', 'platform': '../../bad', 'account_id': '../../1'})
        data = res.get_json()
        self.assertFalse(data['success'])
        self.assertEqual(data.get('error_code'), 'INVALID_CREATOR_ACCOUNT')

        res = _post(client, {'action': 'creator_scrape_account', 'platform': 'douyin', 'account_id': '999'})
        data = res.get_json()
        self.assertFalse(data['success'])
        self.assertEqual(data.get('error_code'), 'INVALID_CREATOR_ACCOUNT')

    def test_creator_data_returns_health_and_media_ids_not_absolute_screenshot_paths(self):
        client = agri_studio.app.test_client()
        res = _post(client, {'action': 'creator_get_data'})
        data = res.get_json()
        self.assertTrue(data['success'])
        self.assertIn('health_summary', data)
        self.assertTrue({'total_accounts', 'stale_accounts', 'risk_accounts'}.issubset(data['health_summary']))
        self.assertIn('accounts_health', data)
        for acc in (data.get('accounts') or {}).values():
            if not isinstance(acc, dict):
                continue
            self.assertIn('data_quality', acc)
            self.assertIn('work_performance', acc)
            screenshots = acc.get('screenshots') or {}
            screenshot_media = acc.get('screenshot_media') or {}
            for key in screenshots:
                media = screenshot_media.get(key)
                self.assertTrue(media and media.get('url', '').startswith('/media/media_'))
                self.assertTrue(media.get('title'))
                self.assertFalse(str(media.get('url')).startswith('/image?path='))

    def test_creator_job_lock_rejects_new_start_when_running(self):
        tmp = Path(tempfile.mkdtemp(prefix='creator-job-test-'))
        with mock.patch.object(api_creator, 'CREATOR_JOBS_DIR', tmp / 'jobs', create=True), \
             mock.patch.object(api_creator, 'CREATOR_CURRENT_JOB_FILE', tmp / 'jobs' / 'current.json', create=True):
            api_creator.CREATOR_JOBS_DIR.mkdir(parents=True, exist_ok=True)
            api_creator._creator_write_json(api_creator.CREATOR_CURRENT_JOB_FILE, {
                'job_id': 'creator_test_running',
                'status': 'running',
                'pid': os.getpid(),
                'started_at': api_creator._creator_now(),
                'lease_until': (api_creator.datetime.now() + api_creator.timedelta(minutes=10)).isoformat(timespec='seconds'),
                'type': 'scrape_all',
                'accounts': ['douyin_1'],
            })
            client = agri_studio.app.test_client()
            res = _post(client, {'action': 'creator_scrape_account', 'platform': 'douyin', 'account_id': '1'})
            data = res.get_json()
            self.assertFalse(data['success'])
            self.assertEqual(data.get('error_code'), 'CREATOR_JOB_RUNNING')
            self.assertEqual(data.get('job', {}).get('job_id'), 'creator_test_running')

    def test_creator_frontend_static_security_gates(self):
        js = (ROOT / 'web/static/js/tabs/creator.js').read_text(encoding='utf-8')
        self.assertIn('function creatorEscapeHtml', js)
        self.assertNotIn('/image?path=', js)
        self.assertIn('creatorRenderLogLine', js)
        self.assertIn('creatorRenderHealthSummary', js)
        self.assertIn('screenshot_media', js)
        self.assertIn('renderWorkPerformance', js)
        self.assertIn('creator-work-performance-panel', (ROOT / 'web/tabs/creator.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
