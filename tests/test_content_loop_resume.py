from datetime import datetime, timedelta
import hashlib

import api_content_loop
import prompt_text_policy


def test_retryable_failure_only_retries_transient_errors():
    assert api_content_loop._retryable_failure("Connection refused: gateway")
    assert api_content_loop._retryable_failure("AI 素材不足，无可合成行")
    assert not api_content_loop._retryable_failure("所有行都因审证或素材不完整被过滤")
    assert not api_content_loop._retryable_failure("矩阵映射不完整")


def test_pending_accounts_skip_delivered_accounts():
    state = {
        "accounts": [
            {"account_key": "douyin_1", "status": "published"},
            {"account_key": "douyin_2", "status": "awaiting_publish"},
            {"account_key": "douyin_3", "status": "failed"},
            {"account_key": "wechat_1", "status": "quality_blocked"},
        ]
    }
    assert api_content_loop._pending_account_keys(state) == ["douyin_3", "wechat_1"]


def test_resume_due_uses_persisted_backoff_timestamp():
    cfg = {"resume_enabled": True, "resume_max_attempts": 3}
    now = datetime.now()
    due = {
        "resume_status": "scheduled",
        "resume_attempts": 1,
        "resume_next_at": (now - timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S"),
    }
    future = {
        **due,
        "resume_next_at": (now + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S"),
    }
    assert api_content_loop._resume_due(cfg, due, now)
    assert not api_content_loop._resume_due(cfg, future, now)


def test_single_account_count_is_not_expanded_to_six(monkeypatch):
    captured = {}
    state = {
        "cycle_id": "test-cycle",
        "status": "planning",
        "accounts": [],
        "checkpoint": {
            "plans": [{
                "account_key": "douyin_1",
                "matrix_account_id": "account-1",
                "account_name": "抖音号1",
            }],
            "seeds": [{
                "title": "测试标题",
                "account_plan": {
                    "account_key": "douyin_1",
                    "matrix_account_id": "account-1",
                },
            }],
        },
    }
    monkeypatch.setattr(api_content_loop, "_load_state", lambda: state)
    monkeypatch.setattr(api_content_loop, "_save_state", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(api_content_loop, "load_config", lambda: {
        **api_content_loop.DEFAULT_CONFIG,
        "run_reviews_before_plan": False,
    })
    monkeypatch.setattr(api_content_loop.api_daily_ops, "set_thread_orchestration_generation", lambda *_: None)
    monkeypatch.setattr(api_content_loop.api_daily_ops, "release_orchestration_slot", lambda *_, **__: None)
    monkeypatch.setattr(
        api_content_loop.api_daily_ops,
        "resume_latest_daily_ai_recovery",
        lambda **_: {"success": False, "error": "无快照"},
    )

    def fake_start(**kwargs):
        captured.update(kwargs)
        return {"success": True, "run": {"run_id": "r1", "job_ids": ["j1"]}}

    monkeypatch.setattr(api_content_loop.api_daily_ops, "start_daily_video_workflow", fake_start)
    api_content_loop._run_cycle(
        "test-cycle", generation=1, only_account_keys=["douyin_1"], resume=True
    )
    assert captured["count"] == 1
    assert captured["ai_count"] == 1
    assert captured["path_config"]["ai_count"] == 1


def test_strict_binding_rejects_when_no_video_exists():
    row = {
        "title": "严格绑定测试",
        "raw": {
            "strict_content_media_binding": True,
            "content_binding_id": "bind-1",
            "required_material_counts": {"image": 3, "video": 2},
            "material_paths": ["/tmp/a.jpg", "/tmp/b.jpg", "/tmp/c.jpg"],
            "material_slots": [
                {"path": "/tmp/a.jpg", "type": "image", "content_binding_id": "bind-1"},
                {"path": "/tmp/b.jpg", "type": "image", "content_binding_id": "bind-1"},
                {"path": "/tmp/c.jpg", "type": "image", "content_binding_id": "bind-1"},
            ],
            "ai_media_generation": {
                "planned_images": 3,
                "planned_videos": 2,
                "image_count": 3,
                "video_count": 0,
            },
        },
    }
    errors = api_content_loop.api_daily_ops._daily_ai_media_contract_errors([row])
    assert errors
    assert "严格绑定失败" in errors[0]
    assert "视频0/2" in errors[0]


def test_remix_skips_accounts_that_already_have_a_video():
    state = {
        "accounts": [
            {"account_key": "douyin_1", "status": "awaiting_publish"},
            {"account_key": "douyin_2", "status": "quality_blocked"},
            {"account_key": "douyin_3", "status": "failed"},
            {"account_key": "wechat_1", "status": "producing"},
        ]
    }
    assert api_content_loop._remix_account_keys(state) == ["douyin_3", "wechat_1"]


def test_recovery_row_keeps_only_unfinished_accounts():
    ops = api_content_loop.api_daily_ops
    done = {"title": "已完成", "raw": {"account_plan_key": "douyin_1"}}
    failed = {"title": "失败", "raw": {"account_key": "douyin_3"}}
    legacy = {"title": "旧快照"}
    assert not ops.recovery_row_allowed(done, ["douyin_3"])
    assert ops.recovery_row_allowed(failed, ["douyin_3"])
    assert ops.recovery_row_allowed(legacy, ["douyin_3"])
    assert ops.recovery_row_allowed(done, None)


def test_tts_circuit_survives_and_blocks_dead_proxy():
    import api_video
    box = api_video._tts_runtime()
    box.edge_until = 0
    box.sovits_until = 0
    box.dead_proxies.clear()
    api_video._mark_proxy_route_dead("http://127.0.0.1:7897", seconds=60)
    assert api_video._proxy_route_blocked("http://127.0.0.1:7897")
    assert not api_video._proxy_route_blocked(None)
    api_video._open_edge_circuit(seconds=60)
    api_video._open_sovits_circuit(seconds=60)
    assert api_video._edge_circuit_open()
    assert api_video._sovits_circuit_open()
    assert "-preset" in api_video._FINAL_X264_ARGS
    assert api_video._FINAL_X264_ARGS[api_video._FINAL_X264_ARGS.index("-preset") + 1] == "veryfast"
    assert "30" not in api_video._FINAL_X264_ARGS
    api_video._mark_proxy_route_dead(None, seconds=60)
    assert None not in api_video._edge_proxy_attempts()
    assert None not in api_video._edge_proxy_attempts("http://127.0.0.1:7897")
    box.edge_until = 0
    box.sovits_until = 0
    box.dead_proxies.clear()


def test_strict_binding_accepts_flexible_bound_counts():
    title = "同一内容"
    copywriting = "同一口播"
    plan_id = "plan-1"
    binding_id = hashlib.sha256(
        f"{plan_id}|{title}|{copywriting}".encode("utf-8")
    ).hexdigest()[:24]
    slots = [
        {"path": f"/tmp/i{x}.jpg", "type": "image", "content_binding_id": binding_id}
        for x in range(2)
    ] + [
        {"path": f"/tmp/v{x}.mp4", "type": "video", "content_binding_id": binding_id}
        for x in range(1)
    ]
    row = {
        "title": title,
        "copywriting": copywriting,
        "raw": {
            "account_plan_id": plan_id,
            "strict_content_media_binding": True,
            "content_binding_id": binding_id,
            "required_material_counts": {"image": 3, "video": 2},
            "material_paths": [slot["path"] for slot in slots],
            "material_slots": slots,
            "ai_media_generation": {
                "planned_images": 3,
                "planned_videos": 2,
                "image_count": 2,
                "video_count": 1,
            },
        },
    }
    assert api_content_loop.api_daily_ops._daily_ai_media_contract_errors([row]) == []


def test_mix_gate_rejects_text_changed_after_media_generation(tmp_path, monkeypatch):
    title = "原始标题"
    original_copy = "原始口播"
    plan_id = "plan-1"
    binding_id = hashlib.sha256(
        f"{plan_id}|{title}|{original_copy}".encode("utf-8")
    ).hexdigest()[:24]
    slots = []
    items = []
    for index, kind in enumerate(["image", "image", "image", "video", "video"]):
        suffix = ".jpg" if kind == "image" else ".mp4"
        path = tmp_path / f"m{index}{suffix}"
        path.write_bytes(b"test")
        slot = {
            "path": str(path),
            "type": kind,
            "slot_index": index,
            "content_binding_id": binding_id,
        }
        slots.append(slot)
        items.append({"path": str(path), "type": kind, "selected": True})
    row = {
        "title": title,
        "copywriting": "生成素材后被修改的口播",
        "raw": {
            "account_plan_id": plan_id,
            "strict_content_media_binding": True,
            "content_binding_id": binding_id,
            "required_material_counts": {"image": 3, "video": 2},
            "material_paths": [slot["path"] for slot in slots],
            "material_slots": slots,
        },
    }
    monkeypatch.setattr(
        api_content_loop.api_matrix_publish,
        "is_readable_media_path",
        lambda *_args, **_kwargs: True,
    )
    monkeypatch.setattr(
        api_content_loop.api_matrix_publish,
        "is_sensitive_media_path",
        lambda *_args, **_kwargs: False,
    )
    _, _, error = api_content_loop.api_matrix_publish._validate_fast_mix_request(
        [row], items
    )
    assert "严格绑定失败" in error


def test_person_policy_defaults_to_no_people():
    policy = api_content_loop.api_daily_ops._person_composition_policy(
        "雨后大棚排水沟", "检查排水是否顺畅"
    )
    assert "本镜不需要人物" in policy
    assert "禁止出现人物" in policy


def test_person_policy_places_explicit_people_in_lower_frame():
    policy = api_content_loop.api_daily_ops._person_composition_policy(
        "农户检查棚膜", "农户上手摸棚膜和骨架"
    )
    assert "本镜需要人物" in policy
    assert "画面下半部分" in policy


def test_chinese_people_guard_does_not_add_people_to_empty_scene():
    empty_scene = "无人镜头，只拍摄大棚排水沟和水流。"
    assert prompt_text_policy.enforce_chinese_people(empty_scene) == empty_scene


def test_aerial_scene_is_used_sparingly_for_large_agriculture():
    ground = api_content_loop.api_daily_ops._aerial_composition_policy(
        "连片稻田", "展示稻田规模", 3
    )
    aerial = api_content_loop.api_daily_ops._aerial_composition_policy(
        "连片稻田", "展示稻田规模", 4
    )
    assert "不使用航拍" in ground
    assert "无人机中高空航拍" in aerial


def test_aerial_scene_is_not_used_for_detail_or_people():
    detail = api_content_loop.api_daily_ops._aerial_composition_policy(
        "农户检查大棚骨架", "农户上手摸棚膜和骨架", 4
    )
    assert "不使用航拍" in detail


def test_media_timeline_follows_voiceover_not_fixed_generation_order():
    meta = {
        "anchors": [
            {"anchor": "大棚整体外观", "sentence": "先看大棚整体情况"},
            {"anchor": "排水沟水流", "sentence": "再看雨后排水是否顺畅"},
            {"anchor": "棚膜细节", "sentence": "检查棚膜剩余年限"},
            {"anchor": "合同封皮", "sentence": "最后核对合同边界"},
            {"anchor": "货车驶入道路", "sentence": "测试货车能否驶入和掉头"},
        ]
    }
    timeline = api_content_loop.api_daily_ops._plan_media_timeline(meta, 3, 2)
    assert timeline.count("image") == 3
    assert timeline.count("video") == 2
    assert timeline != ["image", "image", "image", "video", "video"]
    assert timeline[1] == "video"
    assert timeline[4] == "video"
