import json
import stat
from pathlib import Path

import api_foreign_trade as ft


def _configure_storage(monkeypatch, tmp_path):
    data_dir = tmp_path / "foreign_trade"
    monkeypatch.setattr(ft, "DATA_DIR", data_dir)
    monkeypatch.setattr(ft, "BUYERS_MASTER", data_dir / "buyers_master.json")
    monkeypatch.setattr(ft, "CRM_CACHE", data_dir / "crm_cache.json")
    monkeypatch.setattr(ft, "CRM_CSV", data_dir / "missing.csv")
    monkeypatch.setattr(ft, "SOCIAL_OPS_FILE", data_dir / "social_ops.json")
    monkeypatch.setattr(ft, "EVIDENCE_DIR", data_dir / "evidence")
    monkeypatch.setattr(ft, "SOCIAL_EXECUTION_NOTE", tmp_path / "missing_execution_note.md")
    monkeypatch.setattr(ft, "FT_CONTENT_ROOT", tmp_path / "content")
    uqd_root = tmp_path / "UQD资料"
    uqd_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ft, "UQD_DOCS_ROOT", uqd_root)
    monkeypatch.setattr(ft, "UQD_HISTORY_DIR", uqd_root / "06_运行历史与交接档案")
    monkeypatch.setattr(ft, "UQD_EVIDENCE_DIR", uqd_root / "07_全量截图与操作证据" / "社媒与客拓操作证据")
    monkeypatch.setattr(ft, "UQD_MEDIA_DIR", uqd_root / "08_短视频脚本与多媒体资产")
    monkeypatch.setattr(ft, "UQD_BUYERS_DIR", uqd_root / "09_买家数据库与客拓SOP" / "买家与商机主数据库")
    return data_dir


def test_social_ops_prefers_screenshot_over_link(monkeypatch, tmp_path):
    data_dir = _configure_storage(monkeypatch, tmp_path)
    data_dir.mkdir(parents=True, exist_ok=True)
    shot = data_dir / "wechat-sent.png"
    shot.write_bytes(b"\x89PNG\r\n")
    result = ft.social_ops_add_record({
        "platform": "wechat", "stage": "rfq", "subject": "样品四问",
        "evidence": "https://example.com/thread",
        "screenshots": [str(shot)],
    })
    assert result["success"] is True
    assert result["record"]["evidence"].endswith("wechat-sent.png")
    assert result["record"]["evidence"].startswith("/ft-evidence/")
    assert result["record"]["screenshots"] == ["https://example.com/thread"]


def test_safe_evidence_publishes_workbench_urls(monkeypatch, tmp_path):
    data_dir = _configure_storage(monkeypatch, tmp_path)
    ev = data_dir / "evidence" / "2026-08-19"
    ev.mkdir(parents=True)
    shot = ev / "lanke.png"
    shot.write_bytes(b"png")
    assert ft._safe_evidence("/static/ft_evidence/2026-08-19/lanke.png") == "/ft-evidence/2026-08-19/lanke.png"
    assert ft._safe_evidence(str(shot)) == "/ft-evidence/2026-08-19/lanke.png"
    assert ft._safe_evidence("/Users/nobody/secret.png") == ""


def test_safe_evidence_keeps_screenshot_folder_without_copying(monkeypatch, tmp_path):
    data_dir = _configure_storage(monkeypatch, tmp_path)
    data_dir.mkdir(parents=True, exist_ok=True)
    shot = ft.UQD_DOCS_ROOT / "07_全量截图与操作证据" / "2026-10-06" / "desk.webp"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(b"webp")

    published = ft._safe_evidence(str(shot))
    short = ft._safe_evidence("/ft-evidence/2026-10-06/desk.webp")

    assert published == "/ft-evidence/07_全量截图与操作证据/2026-10-06/desk.webp"
    assert short == published
    assert not (ft.EVIDENCE_DIR / "2026-10-06" / "desk.webp").exists()
    assert ft._evidence_ref_is_present(short) is True


def test_history_links_mark_missing_files_and_unwrap_external_urls(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    monkeypatch.setattr(ft, "_evidence_name_roots", lambda: (tmp_path / "no-evidence",))
    folder = tmp_path / "bot"
    folder.mkdir()
    links = ft.normalize_history_links("matrix-officer", folder, [
        {"url": "/ft-evidence/https://example.com/post/1", "kind": "screenshot", "title": "外部"},
        {"url": "/ops-evidence/matrix-officer/missing.png", "title": "不存在"},
        {"url": "/static/screenshots/keep.png", "title": "静态"},
        {"url": "/ft-evidence/a.webp; /ft-evidence/b.webp", "kind": "screenshot"},
    ])

    assert links[0]["url"] == "https://example.com/post/1"
    assert links[1]["missing"] is True
    assert links[2]["url"] == "/static/screenshots/keep.png"
    assert links[2].get("missing") is not True
    assert [item["url"] for item in links[3:]] == ["/ft-evidence/a.webp", "/ft-evidence/b.webp"]
    assert all(item.get("missing") is True for item in links[3:])


def test_social_network_gate_prefers_fresh_fixed_social_guard(monkeypatch, tmp_path):
    status_file = tmp_path / "status.env"
    status_file.write_text(
        "checked_at=2026-08-14T11:34:02+0800\n"
        "health=ok\nreason=configured_ip_matches_and_social_reachable\n"
        "expected_ip=101.193.87.55\nconfigured_ip=101.193.87.55\n"
        "exit_ip=101.193.87.55\nleak_count=0\n"
        "facebook_http=200\nwhatsapp_http=200\nx_http=200\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ft, "SOCIAL_GUARD_STATUS_FILE", status_file)
    monkeypatch.setattr(ft, "SOCIAL_GUARD_MAX_AGE_SECONDS", 600)
    monkeypatch.setattr(ft.time, "time", lambda: status_file.stat().st_mtime + 10)
    monkeypatch.setattr(ft.urllib.request, "urlopen", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("不应检测普通机场出口")))
    ft._SOCIAL_NETWORK_CACHE.update({"at": 0.0, "value": None})

    result = ft.social_network_preflight(force=True)

    assert result["publish_allowed"] is True
    assert result["ip"] == "101.193.87.55"
    assert result["source"] == "iproyal_guard"
    assert result["guard_health"] == "ok"


def test_social_network_gate_blocks_leaked_social_traffic(monkeypatch, tmp_path):
    status_file = tmp_path / "status.env"
    status_file.write_text(
        "checked_at=2026-08-16T07:50:00+0800\n"
        "health=failed\nreason=social_traffic_leaked_to_other_proxy\n"
        "expected_ip=101.193.87.55\nconfigured_ip=101.193.87.55\n"
        "exit_ip=101.193.87.55\nleak_count=2\n"
        "facebook_http=200\nwhatsapp_http=200\nx_http=200\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ft, "SOCIAL_GUARD_STATUS_FILE", status_file)
    monkeypatch.setattr(ft, "SOCIAL_GUARD_MAX_AGE_SECONDS", 600)
    monkeypatch.setattr(ft.time, "time", lambda: status_file.stat().st_mtime + 10)
    ft._SOCIAL_NETWORK_CACHE.update({"at": 0.0, "value": None})

    result = ft.social_network_preflight(force=True)

    assert result["publish_allowed"] is False
    assert any("未走固定出口" in item for item in result["blockers"])


def test_social_network_gate_fails_closed_when_exit_ip_is_unverified(monkeypatch, tmp_path):
    status_file = tmp_path / "status.env"
    status_file.write_text(
        "checked_at=2026-08-20T17:13:42+0800\n"
        "health=ok\nreason=fixed_ip_and_no_social_leak\n"
        "expected_ip=101.193.87.55\nconfigured_ip=101.193.87.55\n"
        "exit_ip=none\nleak_count=0\n"
        "facebook_http=200\nwhatsapp_http=200\nx_http=200\nlinkedin_http=200\ntiktok_http=200\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ft, "SOCIAL_GUARD_STATUS_FILE", status_file)
    monkeypatch.setattr(ft, "SOCIAL_GUARD_MAX_AGE_SECONDS", 600)
    monkeypatch.setattr(ft.time, "time", lambda: status_file.stat().st_mtime + 10)
    ft._SOCIAL_NETWORK_CACHE.update({"at": 0.0, "value": None})

    result = ft.social_network_preflight(force=True)

    assert result["publish_allowed"] is False
    assert result["risk_level"] == "high"
    assert any("无法确认" in item for item in result["blockers"])


def test_iproyal_guard_has_no_embedded_proxy_password_and_fails_closed():
    script = (Path(__file__).parents[1] / "scripts" / "iproyal_guard.sh").read_text(encoding="utf-8")
    assert "  password:" not in script
    assert 'elif [[ -z "$EXIT_IP" ]]' in script
    assert 'chmod 600 "$STATUS_FILE" "$CONN_JSON" "$LEAK_JSON"' in script


def test_social_network_gate_blocks_latest_unresolved_account_challenge(monkeypatch, tmp_path):
    data_dir = _configure_storage(monkeypatch, tmp_path)
    data_dir.mkdir(parents=True, exist_ok=True)
    ft._write_social_ops({"version": 3, "records": [{
        "record_id": "li-challenge", "platform": "linkedin", "stage": "session_check",
        "status": "blocked", "result": "出现身份验证 checkpoint", "happened_at": "2026-08-20T18:00:00",
    }], "daily_plan": {"items": []}})
    monkeypatch.setattr(ft, "_social_guard_preflight", lambda: {
        "success": True, "publish_allowed": True, "risk_level": "low", "blockers": [],
        "recommendation": "网络正常", "checked_at": "2026-08-20T18:01:00",
    })

    result = ft.social_network_preflight(force=True)

    assert result["publish_allowed"] is False
    assert result["account_blockers"][0]["platform"] == "linkedin"
    assert "账号挑战" in result["blockers"][0]


def test_safe_web_url_rejects_active_content():
    assert ft._safe_web_url("javascript:alert(1)") == ""
    assert ft._safe_web_url("example.com") == "https://example.com"


def test_buyer_save_deduplicates_and_hardens_permissions(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    ft._save_buyers_master([
        {"record_id": "a", "company": "Acme", "website": "https://www.acme.com", "email": ""},
        {"record_id": "b", "company": "ACME Ltd", "website": "acme.com", "email": "sales@acme.com"},
    ])
    payload = json.loads(ft.BUYERS_MASTER.read_text(encoding="utf-8"))
    assert payload["total"] == 1
    assert payload["buyers"][0]["email"] == "sales@acme.com"
    assert stat.S_IMODE(ft.BUYERS_MASTER.stat().st_mode) == 0o600
    assert stat.S_IMODE(ft.CRM_CACHE.stat().st_mode) == 0o600


def test_sync_crm_rejects_duplicate(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    ft._save_buyers_master([{"record_id": "a", "company": "Acme", "email": "sales@acme.com"}])
    result = ft.sync_crm({"company": "Acme copy", "email": "SALES@ACME.COM"})
    assert result["success"] is False
    assert result["error_code"] == "DUPLICATE_BUYER"


def test_uqd_buyer_keeps_four_channel_attribution(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    result = ft.sync_crm({
        "company": "Cooling Integrator",
        "product_lanes": ["uqd"],
        "preferred_channel": "linkedin",
    })
    assert result["success"] is True
    row = ft._load_buyers_master()[0]
    assert row["product_lanes"] == ["uqd"]
    assert row["preferred_channel"] == "linkedin"
    assert set(ft.ACTIVE_SOCIAL_PLATFORMS).issubset(set(row["channels"]))


def test_social_ops_accepts_wechat_and_email_supplier_records(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    wechat = ft.social_ops_add_record({
        "platform": "wechat", "stage": "rfq", "product": "uqd",
        "subject": "蓝科谭总微信：样品单价/MOQ/周期/抵货款",
        "company": "上海蓝科电气有限公司",
        "result": "已发样品四问",
    })
    email = ft.social_ops_add_record({
        "platform": "email", "stage": "rfq", "product": "uqd",
        "subject": "蓝科规格书回函",
        "company": "上海蓝科电气有限公司",
        "result": "四份规格书已收",
    })
    assert wechat["success"] is True
    assert email["success"] is True
    assert wechat["record"]["platform"] == "wechat"
    assert email["record"]["platform"] == "email"
    assert wechat["summary"]["platform_counts"]["wechat"] == 1
    assert email["summary"]["platform_counts"]["email"] == 1
    assert wechat["platform_meta"]["wechat"] == "微信"
    assert email["summary"]["stage_counts"]["supplier_rfq_sent"] == 2
    assert email["summary"]["stage_counts"].get("buyer_rfq_received", 0) == 0


def test_buyer_rfq_is_separate_from_supplier_inquiry(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    ft.social_ops_add_record({"platform": "1688", "stage": "rfq", "subject": "向工厂问阶梯价", "quantity": 6})
    result = ft.social_ops_add_record({"platform": "linkedin", "stage": "buyer_rfq_received", "subject": "买家发来正式RFQ"})
    summary = result["summary"]
    assert summary["stage_counts"]["supplier_rfq_sent"] == 6
    assert summary["stage_counts"]["buyer_rfq_received"] == 1
    assert summary["buyer_stage_counts"]["buyer_rfq_received"] == 1


def test_guardrails_do_not_inflate_output_plan(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    result = ft.social_ops_save_plan({"items": [
        {"id": "rest", "text": "LinkedIn静养，不加人", "stages": ["session_check"], "done": True},
        {"id": "buyer", "text": "完成5次精准买家触达", "stages": ["connection"], "target": 5, "done": False},
    ]})
    assert result["summary"]["plan_done"] == 0
    assert result["summary"]["plan_total"] == 1
    assert result["summary"]["guardrail_done"] == 1
    assert result["summary"]["guardrail_total"] == 1


def test_buyer_touch_is_required_for_effective_business_day(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    before = ft.social_ops_add_record({"platform": "1688", "stage": "supplier_rfq_sent", "subject": "供应商询价"})
    assert before["summary"]["operating_rhythm"]["daily_gate"]["effective"] is False
    after = ft.social_ops_add_record({"platform": "linkedin", "stage": "connection", "subject": "精准买家触达"})
    assert after["summary"]["operating_rhythm"]["daily_gate"]["effective"] is True


def test_strategy_update_persists_weekly_plan_and_platform_direction(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    result = ft.social_ops_save_plan({
        "weekly_plan": {"focus": "买家验证", "items": [{"id": "touch", "text": "完成5次买家触达"}]},
        "platform_updates": {"linkedin": {"cadence": "每周3-5个高精准邀请"}},
    })
    assert result["weekly_plan"]["focus"] == "买家验证"
    assert result["platforms"]["linkedin"]["cadence"] == "每周3-5个高精准邀请"


def test_growth_roadmap_contains_all_six_horizons_and_daily_execution(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)

    result = ft.social_ops_status()

    assert [item["id"] for item in result["growth_roadmap"]] == [
        "7d", "15d", "30d", "3m", "6m", "1y",
    ]
    assert all(item["acceptance"] for item in result["growth_roadmap"])
    assert len(result["weekly_execution"]) == 7
    assert {item["weekday"] for item in result["weekly_execution"]} == set(range(7))
    assert any("LinkedIn" in task for day in result["weekly_execution"] for task in day["tasks"])
    assert result["strategy_statement"] == "LinkedIn主动开发为主、行业社区建立专业信任、官网承接转化、短视频提供证据"


def test_v3_migration_replaces_old_high_volume_plan_with_buyer_validation_plan(monkeypatch, tmp_path):
    data_dir = _configure_storage(monkeypatch, tmp_path)
    data_dir.mkdir(parents=True, exist_ok=True)
    ft.SOCIAL_OPS_FILE.write_text(json.dumps({
        "version": 2,
        "daily_plan": {"focus": "旧计划", "items": [{"id": "browse", "text": "刷20条", "done": True}]},
        "records": [], "reviews": [],
    }), encoding="utf-8")

    result = ft.social_ops_status()

    assert result["version"] == 3
    assert "LinkedIn精准买家触达" in result["daily_plan"]["focus"]
    assert any(item["id"] == "buyer_touch" for item in result["daily_plan"]["items"])
    assert not any(item["id"] == "browse" for item in result["daily_plan"]["items"])


def test_evidence_coverage_counts_multiple_local_files(monkeypatch, tmp_path):
    data_dir = _configure_storage(monkeypatch, tmp_path)
    evidence = data_dir / "evidence" / "2026-08-20"
    evidence.mkdir(parents=True)
    (evidence / "a.jpg").write_bytes(b"a")
    (evidence / "b.jpg").write_bytes(b"b")
    ft._write_social_ops({"version": 2, "records": [{
        "record_id": "multi", "happened_at": "2026-08-20T10:00:00", "platform": "linkedin",
        "stage": "session_check", "subject": "两张截图", "quantity": 1, "metrics": {},
        "evidence": "/ft-evidence/2026-08-20/a.jpg; /ft-evidence/2026-08-20/b.jpg",
    }], "daily_plan": {"items": []}})
    result = ft.social_ops_status()
    assert result["summary"]["evidence"]["records_with_evidence"] == 1
    assert result["summary"]["evidence"]["local_refs"] == 2
    assert result["summary"]["evidence"]["missing_local_refs"] == []


def test_social_ops_records_real_evidence_and_aggregates(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    result = ft.social_ops_add_record({
        "platform": "x", "stage": "published", "product": "uqd",
        "subject": "UQD compatibility guide", "evidence": "https://x.com/acme/status/1",
        "metrics": {"views": 120, "likes": 8}, "next_action": "reply to engineers",
    })
    assert result["success"] is True
    assert result["summary"]["stage_counts"]["published"] == 1
    assert result["summary"]["metrics"]["views"] == 120
    assert result["records"][0]["evidence"].startswith("https://x.com/")
    assert stat.S_IMODE(ft.SOCIAL_OPS_FILE.stat().st_mode) == 0o600


def test_social_ops_plan_keeps_incomplete_items_incomplete(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    result = ft.social_ops_save_plan({"focus": "UQD first", "items": [
        {"id": "a", "text": "Publish one video", "done": False},
        {"id": "b", "text": "Contact five buyers", "done": True},
    ]})
    assert result["summary"]["plan_done"] == 1
    assert result["summary"]["plan_total"] == 2
    assert result["daily_plan"]["focus"] == "UQD first"


def test_social_ops_quantified_execution_updates_plan_and_optimization(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    ft.social_ops_save_plan({"items": [
        {"id": "browse", "text": "Browse 20", "stages": ["browse_video"], "target": 20, "done": False},
        {"id": "publish", "text": "Publish 1", "stages": ["published"], "target": 1, "done": False},
    ]})
    ft.social_ops_add_record({
        "platform": "tiktok", "stage": "browse_video", "subject": "liquid cooling feed", "quantity": 20,
    })
    result = ft.social_ops_add_record({
        "platform": "tiktok", "stage": "published", "subject": "UQD guide", "content_id": "uqd-001",
        "evidence": "https://www.tiktok.com/@acme/video/1", "metrics": {"views": 100, "likes": 1},
    })
    assert result["summary"]["stage_counts"]["browse_video"] == 20
    assert result["summary"]["plan_done"] == 2
    assert any(row["issue"] == "发布后没有完整追踪" for row in result["summary"]["optimization"])

    followup = ft.social_ops_add_record({
        "platform": "tiktok", "stage": "interaction_followup", "subject": "UQD guide 24h",
        "content_id": "uqd-001", "metrics": {"views": 150, "likes": 2, "comments": 1},
    })
    assert followup["summary"]["metrics"]["views"] == 150
    assert followup["summary"]["metrics"]["likes"] == 2


def test_social_ops_recovers_only_verified_execution_history(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    note = tmp_path / "execution_note.md"
    note.write_text(
        "TikTok：简介已改为 UQD\n"
        "X：名称已改为 UQD\n"
        "Facebook：已创建 UQD 主页\n"
        "TikTok续测：上传失败\n"
        "Facebook首帖：上传失败\n"
        "X首帖：已于2026-08-13发布，帖子ID `2087913784459538443`，公开地址 "
        "`https://x.com/Qwertasdf143269/status/2087913784459538443`\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ft, "SOCIAL_EXECUTION_NOTE", note)

    result = ft.social_ops_status()

    assert result["summary"]["stage_counts"]["account_setup"] == 3
    assert result["summary"]["stage_counts"]["publish_blocked"] == 2
    assert result["summary"]["stage_counts"]["published"] == 1
    published = next(row for row in result["records"] if row["stage"] == "published")
    assert published["source"] == "execution_note"
    assert published["evidence"].endswith("/2087913784459538443")


def test_social_ops_surfaces_blocked_login_as_p0(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    result = ft.social_ops_add_record({
        "platform": "linkedin", "stage": "session_check", "subject": "LinkedIn登录检查",
        "result": "会话失效，停在密码登录页", "status": "blocked",
    })

    assert result["summary"]["stage_counts"]["session_check"] == 1
    assert any(row["issue"] == "平台登录会话失效" for row in result["summary"]["optimization"])

    recovered = ft.social_ops_add_record({
        "platform": "linkedin", "stage": "session_check", "subject": "LinkedIn登录复检",
        "result": "信息流正常加载", "status": "closed",
    })
    assert not any(row["issue"] == "平台登录会话失效" for row in recovered["summary"]["optimization"])


def test_update_crm_allows_explicit_clear(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    ft._save_buyers_master([{
        "record_id": "local-1", "company": "Acme", "email": "sales@acme.com",
        "whatsapp": "+1 555 0100", "note": "old", "next_followup": "2026-08-20",
    }])
    result = ft.update_crm({
        "record_id": "local-1", "email": "", "whatsapp": "", "note": "", "next_followup": "",
    })
    assert result["success"] is True
    row = ft._load_buyers_master()[0]
    assert row["email"] == ""
    assert row["whatsapp"] == ""
    assert row["note"] == ""
    assert row["next_followup"] == ""


def test_content_job_rejects_directory_escape(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    assert ft.content_status({"job_id": "../../etc"}) == {"success": False, "error": "非法任务编号"}


def test_partial_video_output_is_not_success(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    job_id = "ft_drip_tiktok_20260812_120000"
    out_dir = ft.FT_CONTENT_ROOT / job_id
    video_dir = out_dir / "video_1"
    video_dir.mkdir(parents=True)

    def fake_run(*_args, **_kwargs):
        (video_dir / "media_1.mp4").write_bytes(b"0" * 10001)
        return type("Result", (), {"returncode": 0})()

    monkeypatch.setattr("subprocess.run", fake_run)
    ft._ft_run_grok_pipeline(job_id, "comfy_grok", ["one", "two", "three"])
    assert (out_dir / "DONE").read_text(encoding="utf-8") == "failed_text_video"
    assert "期望 3 段，实际 1 段" in (out_dir / "STATUS").read_text(encoding="utf-8")


def test_social_network_gate_blocks_cloud_asn(monkeypatch):
    monkeypatch.setattr(ft, "SOCIAL_GUARD_STATUS_FILE", Path("/nonexistent/social-guard-status.env"))
    ft._SOCIAL_NETWORK_CACHE.update({"at": 0.0, "value": None})
    monkeypatch.setattr(ft.urllib.request, "urlopen", lambda *_a, **_k: type("R", (), {
        "read": lambda self: b"52.195.180.90",
        "__enter__": lambda self: self,
        "__exit__": lambda self, *_args: None,
    })())
    monkeypatch.setattr(ft, "_fetch_json", lambda *_a, **_k: {
        "status": "success", "country": "Japan", "countryCode": "JP",
        "regionName": "Tokyo", "city": "Tokyo", "isp": "Amazon Technologies Inc.",
        "org": "AWS EC2", "as": "AS16509 Amazon.com, Inc.",
    })
    result = ft.social_network_preflight(force=True)
    assert result["publish_allowed"] is False
    assert result["cloud_ip"] is True
    assert result["risk_level"] == "high"


def test_social_network_gate_allows_fixed_non_cloud_exit(monkeypatch):
    monkeypatch.setattr(ft, "SOCIAL_GUARD_STATUS_FILE", Path("/nonexistent/social-guard-status.env"))
    ft._SOCIAL_NETWORK_CACHE.update({"at": 0.0, "value": None})
    monkeypatch.setattr(ft.urllib.request, "urlopen", lambda *_a, **_k: type("R", (), {
        "read": lambda self: b"203.0.113.10",
        "__enter__": lambda self: self,
        "__exit__": lambda self, *_args: None,
    })())
    monkeypatch.setattr(ft, "_fetch_json", lambda *_a, **_k: {
        "status": "success", "country": "United States", "countryCode": "US",
        "regionName": "California", "city": "Los Angeles", "isp": "Residential ISP",
        "org": "Residential ISP", "as": "AS64500 Residential ISP",
    })
    monkeypatch.delenv("FT_SOCIAL_EXPECTED_COUNTRY", raising=False)
    result = ft.social_network_preflight(force=True)
    assert result["publish_allowed"] is True
    assert result["cloud_ip"] is False


def test_buyer_save_keeps_different_contacts_at_same_company(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    ft._save_buyers_master([
        {"record_id": "rajiv", "company": "Equinix (Singapore)", "website": "https://www.equinix.sg/", "contact": "Rajiv Nambiar · Director"},
        {"record_id": "yuzhe", "company": "Equinix (APAC)", "website": "equinix.sg", "contact": "YU ZHE (Procurement)"},
        {"record_id": "yuzhe-dup", "company": "Equinix", "website": "equinix.sg", "contact": "Yu Zhe", "email": "yz@equinix.sg"},
    ])
    rows = ft._load_buyers_master()
    assert [r["record_id"] for r in rows] == ["rajiv", "yuzhe"]
    assert rows[1]["email"] == "yz@equinix.sg"


def test_sync_crm_allows_second_contact_at_same_company(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    monkeypatch.setattr(ft, "_feishu_cfg", lambda: {"app_token": "", "crm_table": "", "mem_table": ""})
    ft._save_buyers_master([{"record_id": "a", "company": "Molex", "website": "molex.com", "contact": "Mohan Reddy N"}])
    ok = ft.sync_crm({"company": "Molex", "website": "molex.com", "contact": "Jane Doe"})
    assert ok["success"] is True
    dup = ft.sync_crm({"company": "Molex", "website": "molex.com", "contact": "mohan reddy n · Design Engineer"})
    assert dup["error_code"] == "DUPLICATE_BUYER"
    assert len(ft._load_buyers_master()) == 2
