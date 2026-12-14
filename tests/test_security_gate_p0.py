#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 封控门禁：无凭证写/敏感读必须 403；本机 Origin+Token 可通过。"""
import unittest
from unittest import mock

import agri_studio


class SecurityGateP0Tests(unittest.TestCase):
    def setUp(self):
        agri_studio.app.config["TESTING"] = True
        self.client = agri_studio.app.test_client()

    def _post(self, action, body=None, origin=None, token=None, headers=None):
        h = {"Content-Type": "application/json"}
        if origin:
            h["Origin"] = origin
        if token:
            h["X-Agri-Studio-Token"] = token
        if headers:
            h.update(headers)
        payload = {"action": action}
        if body:
            payload.update(body)
        if token:
            payload["_token"] = token
        return self.client.post("/api", json=payload, headers=h)

    def test_unauth_sensitive_read_forbidden(self):
        for action in (
            "get_leads",
            "get_wechat_leads",
            "list_real_profile_media",
            "list_ai_media_today",
            "creator_get_data",
            "daily_ops_status",
            "get_daily_path_config",
            "serial_scheduler_status",
            "video_review_list",
            "video_review_detail",
            "video_review_stats",
            "audit.health_check",
            "sovits_status",
            "growth.order_stats",
            "growth.list_orders",
            "growth.list_members",
            "land.listing_records",
        ):
            r = self._post(action)
            self.assertEqual(r.status_code, 403, action)
            data = r.get_json()
            self.assertEqual(data.get("error_code"), "FORBIDDEN_READ", action)

    def test_unauth_write_forbidden(self):
        for action in (
            "serial_scheduler_start",
            "serial_scheduler_stop",
            "matrix_delete_material_file",
            "save_daily_path_config",
            "asr_pipeline_generate_prompts",
            "resource_send_to_fast_mix",
            "video_review_rerun",
            "video_review_ad_hoc",
            "start_sovits",
            "growth.create_member",
            "growth.use_view_quota",
            "growth.refund_order",
            "land.publish_resource",
            "content_loop_stop_all",
            "content_loop_save_playbook",
        ):
            r = self._post(action, body={"path": "/tmp/x", "config": {}})
            self.assertEqual(r.status_code, 403, action)
            data = r.get_json()
            self.assertEqual(data.get("error_code"), "FORBIDDEN_WRITE", action)

    def test_forged_origin_without_session_token_forbidden(self):
        r = self._post(
            "serial_scheduler_stop",
            origin="http://127.0.0.1:8899",
            token="not-a-real-token",
        )
        self.assertEqual(r.status_code, 403)

    def test_local_page_session_can_read(self):
        # 模拟打开首页拿 session cookie + write_token
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        with self.client.session_transaction() as sess:
            token = sess.get("write_token")
        self.assertTrue(token)
        r = self._post(
            "get_daily_path_config",
            origin="http://127.0.0.1:8899",
            token=token,
        )
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertTrue(data.get("success"), data)

    def test_public_read_still_open(self):
        r = self._post("list_voices")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertTrue(data.get("success"))

    def test_direct_sensitive_get_routes_require_token(self):
        for path in (
            "/api/list_quarantined",
            "/api/get_files_by_tab?tab=manual_review",
            "/api/stream_logs?type=social_douyin",
        ):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 403, path)
            self.assertEqual(r.get_json().get("error_code"), "FORBIDDEN_READ", path)

    def test_local_page_session_can_open_log_stream(self):
        self.client.get("/")
        with self.client.session_transaction() as sess:
            token = sess.get("write_token")
        r = self.client.get(
            f"/api/stream_logs?type=unknown&_token={token}",
            headers={"Origin": "http://127.0.0.1:8899"},
            buffered=False,
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "text/event-stream")

    def test_media_without_referer_forbidden(self):
        r = self.client.get("/media/media_deadbeefcafebabe01234567")
        self.assertIn(r.status_code, (403, 404))

    def test_material_roots_not_entire_home(self):
        roots = agri_studio.api_matrix_publish.material_roots()
        home = str(agri_studio.Path.home().resolve())
        root_strs = [str(r.resolve()) for r in roots]
        self.assertNotIn(home, root_strs)
        self.assertTrue(any("LivePortrait" in s or "Downloads" in s for s in root_strs))


if __name__ == "__main__":
    unittest.main()
