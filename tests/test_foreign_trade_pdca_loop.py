import json
import stat
from datetime import datetime, timedelta
from pathlib import Path

import api_foreign_trade as ft


def _configure_storage(monkeypatch, tmp_path):
    data_dir = tmp_path / "foreign_trade"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ft, "DATA_DIR", data_dir)
    monkeypatch.setattr(ft, "BUYERS_MASTER", data_dir / "buyers_master.json")
    monkeypatch.setattr(ft, "CRM_CACHE", data_dir / "crm_cache.json")
    monkeypatch.setattr(ft, "CRM_CSV", data_dir / "missing.csv")
    monkeypatch.setattr(ft, "SOCIAL_OPS_FILE", data_dir / "social_ops.json")
    monkeypatch.setattr(ft, "EVIDENCE_DIR", data_dir / "evidence")
    monkeypatch.setattr(ft, "STATE_FILE", data_dir / "journey.json")
    monkeypatch.setattr(ft, "MEMORY_FILE", data_dir / "memory.json")
    monkeypatch.setattr(ft, "DECISION_DESK", data_dir / "选品决策台_v1_20260810.json")

    content_dir = tmp_path / "content"
    content_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ft, "FT_CONTENT_ROOT", content_dir)

    uqd_root = tmp_path / "UQD资料"
    monkeypatch.setattr(ft, "UQD_DOCS_ROOT", uqd_root)
    monkeypatch.setattr(ft, "UQD_HISTORY_DIR", uqd_root / "06_运行历史与交接档案")
    monkeypatch.setattr(ft, "UQD_EVIDENCE_DIR", uqd_root / "07_全量截图与操作证据" / "社媒与客拓操作证据")
    monkeypatch.setattr(ft, "UQD_MEDIA_DIR", uqd_root / "08_短视频脚本与多媒体资产")
    monkeypatch.setattr(ft, "UQD_BUYERS_DIR", uqd_root / "09_买家数据库与客拓SOP" / "买家与商机主数据库")

    # 初始化 journey.json 和 memory.json
    (data_dir / "journey.json").write_text(json.dumps({"version": 1, "feedback": [], "tasks": {}}), encoding="utf-8")
    (data_dir / "memory.json").write_text(json.dumps({"version": 1, "records": []}), encoding="utf-8")

    return data_dir


def test_record_action_auto_checks_daily_plan_item(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    today = datetime.now().date().isoformat()

    # 1. 制定今日计划：含一项领英连接任务
    ft.social_ops_save_plan({
        "date": today,
        "focus": "攻坚新马液冷买家",
        "items": [
            {
                "id": "li_connect_task",
                "text": "向Canatec液冷工程师发送带备注连接Note",
                "platform": "linkedin",
                "stages": ["connection"],
                "target": 1,
                "done": False,
                "kind": "output",
            }
        ]
    })

    # 验证初始状态：该项为待办
    st_before = ft.get_ops_loop_status()
    assert st_before["plan_progress"]["output_done"] == 0
    assert st_before["daily_gate"]["effective"] is False

    # 2. 登记实施动作（带有证据截图）
    ev_dir = ft.EVIDENCE_DIR / today
    ev_dir.mkdir(parents=True, exist_ok=True)
    ev_file = ev_dir / "canatec_connect.png"
    ev_file.write_bytes(b"dummy_png")

    rec_res = ft.social_ops_add_record({
        "platform": "linkedin",
        "stage": "connection",
        "company": "Canatec Pte Ltd",
        "subject": "已向Canatec液冷工程师发送UQD连接Note",
        "evidence": f"/ft-evidence/{today}/canatec_connect.png",
        "quantity": 1,
    })

    assert rec_res["success"] is True
    rec = rec_res["record"]
    assert rec["matched_plan_item"] == "li_connect_task"

    # 3. 验证今日计划该项已自动被核销勾选为 True，且每日门禁转为有效
    st_after = ft.get_ops_loop_status()
    assert st_after["plan_progress"]["output_done"] == 1
    assert st_after["daily_gate"]["effective"] is True
    assert st_after["daily_gate"]["buyer_touches"] >= 1


def test_eod_review_tri_ledger_sync_and_rollover(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    today = datetime.now().date().isoformat()
    tomorrow = (datetime.fromisoformat(today) + timedelta(days=1)).date().isoformat()

    # 设立包含完成与未完成的计划
    ft.social_ops_save_plan({
        "date": today,
        "focus": "今日双线推进",
        "items": [
            {"id": "done_task", "text": "已办完项", "platform": "linkedin", "stages": ["connection"], "done": True, "kind": "output"},
            {"id": "pending_task", "text": "未办完待结转项", "platform": "linkedin", "stages": ["dm_sent"], "done": False, "kind": "output"},
        ]
    })

    # 执行收工复盘
    review_res = ft.social_ops_eod_review({
        "date": today,
        "score": 5,
        "summary": "全天高质量推进，完成拓客",
        "blockers": "无明显阻碍",
        "next_one_move": "启动UQD打压测试视频分发并跟进买家",
        "auto_plan_tomorrow": True,
    })

    assert review_res["success"] is True
    rev = review_res["review"]
    assert rev["score"] == 5
    assert rev["next_one_move"] == "启动UQD打压测试视频分发并跟进买家"

    # 1. 验证 social_ops.json
    data = ft._load_social_ops()
    assert any(r["date"] == today for r in data.get("reviews", []))
    assert data["ops_loop"]["last_review_date"] == today
    assert data["ops_loop"]["next_cycle_date"] == tomorrow

    # 验证明日计划自动结转与焦点生成
    next_plan = data.get("daily_plan") or {}
    assert next_plan["date"] == tomorrow
    assert next_plan["focus"] == "启动UQD打压测试视频分发并跟进买家"
    item_texts = [it["text"] for it in next_plan.get("items", [])]
    assert any("[结转] 未办完待结转项" in t for t in item_texts)
    assert any("严格遵守五大红线" in t for t in item_texts)

    # 2. 验证 journey.json 同步
    journey = ft._load_state_unlocked()
    fb = journey.get("feedback") or []
    assert any(f"{today} 收工" in str(item.get("result")) for item in fb)

    # 3. 验证 memory.json 同步
    mem = ft._load_memory()
    mem_records = mem.get("records") or []
    assert any(today in r.get("title", "") for r in mem_records)


def test_ops_loop_status_lifecycle(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    today = datetime.now().date().isoformat()

    # 1. 初始：无今日计划或日期过旧 -> PLAN_NEEDED
    ft.social_ops_save_plan({"date": "2026-08-01", "focus": "旧计划", "items": []})
    st1 = ft.get_ops_loop_status()
    assert st1["current_step"] == "PLAN_NEEDED"

    # 2. 制定今日计划但无记录 -> DO_AND_RECORD
    ft.social_ops_save_plan({"date": today, "focus": "今日新计划", "items": []})
    st2 = ft.get_ops_loop_status()
    assert st2["current_step"] == "DO_AND_RECORD"

    # 3. 产生记录但未收工复盘 -> REVIEW_NEEDED
    ft.social_ops_add_record({"platform": "linkedin", "stage": "connection", "subject": "触达买家"})
    st3 = ft.get_ops_loop_status()
    assert st3["current_step"] == "REVIEW_NEEDED"

    # 4. 执行复盘 -> CYCLE_COMPLETED
    ft.social_ops_eod_review({"date": today, "summary": "今日完成", "auto_plan_tomorrow": False})
    st4 = ft.get_ops_loop_status()
    assert st4["current_step"] == "CYCLE_COMPLETED"


def test_handover_dossier_generation(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    # mock home directory to tmp_path
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    out_dir = tmp_path / "外贸选品"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 写入测试记录和买家主表
    ft.social_ops_add_record({
        "platform": "linkedin",
        "stage": "connection",
        "company": "Canatec Pte Ltd",
        "subject": "发送UQD连接Note",
        "result": "待通过",
    })
    ft._save_buyers_master([{"record_id": "b1", "company": "Canatec Pte Ltd", "email": "info@canatec.com"}])

    res = ft.generate_handover_dossier()
    assert res["success"] is True
    dossier_path = Path(res["dossier_path"])
    assert dossier_path.is_file()

    content = dossier_path.read_text(encoding="utf-8")
    assert "芋灵辉外贸业务全盘交接与运行历史总档案" in content
    assert "【第一章】交接总纲与新人 Day-1 即刻行动指南" in content
    assert "【第二章】选品决策与四品类利润全盘底账" in content
    assert "【第三章】数字基础设施与账户资产清单" in content
    assert "【第四章】供应链与供应商深度交涉档案" in content
    assert "【第五章】海外买家池与重点意向客户全景" in content
    assert "【第六章】全量不可篡改运行历史总索引" in content
    assert "【第七章】日常操作闭环 SOP 与五大不可逾越红线" in content
    assert "【第八章】当前未决事项与未来 30 天作战路线图" in content
    assert "Canatec Pte Ltd" in content


def test_uqd_documents_folder_dual_write_sync(monkeypatch, tmp_path):
    _configure_storage(monkeypatch, tmp_path)
    uqd_root = ft.UQD_DOCS_ROOT
    uqd_hist = ft.UQD_HISTORY_DIR
    uqd_ev = ft.UQD_EVIDENCE_DIR
    uqd_med = ft.UQD_MEDIA_DIR
    uqd_buy = ft.UQD_BUYERS_DIR

    today = datetime.now().date().isoformat()

    # 1. 验证台账动作与状态同步至 06_运行历史与交接档案/social_ops.json
    ft.social_ops_save_plan({"date": today, "focus": "双写验证计划", "items": []})
    assert (uqd_hist / "social_ops.json").is_file()
    hist_ops = json.loads((uqd_hist / "social_ops.json").read_text(encoding="utf-8"))
    assert hist_ops["daily_plan"]["focus"] == "双写验证计划"

    # 2. 验证证据截图同步保存至 07_全量截图与操作证据
    raw_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    ev_rel = ft._save_uploaded_screenshot({"filename": "test_sync.png", "base64": raw_b64}, today)
    assert ev_rel == f"/ft-evidence/{today}/test_sync.png"
    assert (uqd_ev / today / "test_sync.png").is_file()
    assert len((uqd_ev / today / "test_sync.png").read_bytes()) > 0

    # 3. 验证收工复盘三方同步至 06_运行历史与交接档案/journey.json 与 memory.json
    rev_res = ft.social_ops_eod_review({
        "date": today,
        "score": 5,
        "summary": "双写同步测试顺利",
        "next_one_move": "进入下一循环",
    })
    assert rev_res["success"] is True
    assert (uqd_hist / "journey.json").is_file()
    assert (uqd_hist / "memory.json").is_file()
    journey = json.loads((uqd_hist / "journey.json").read_text(encoding="utf-8"))
    assert any("双写同步测试顺利" in str(fb.get("result") or "") for fb in journey.get("feedback", []))
    memory = json.loads((uqd_hist / "memory.json").read_text(encoding="utf-8"))
    assert any("双写同步测试顺利" in str(rec.get("content") or "") for rec in memory.get("records", []))

    # 4. 验证买家主数据库与 CRM 缓存同步至 09_买家数据库与客拓SOP
    sample_buyers = [
        {"record_id": "b_sync_1", "company": "Cooling Tech Hub", "email": "contact@coolingtech.com", "region": "Singapore"}
    ]
    ft._save_buyers_master(sample_buyers)
    assert (uqd_buy / "buyers_master.json").is_file()
    assert (uqd_buy / "crm_cache.json").is_file()
    saved_buyers = json.loads((uqd_buy / "buyers_master.json").read_text(encoding="utf-8"))
    assert any(b["company"] == "Cooling Tech Hub" for b in saved_buyers.get("buyers", []))

    # 单独调用 _save_crm_cache 也能保证 UQD 同步
    ft._save_crm_cache([{"record_id": "b_sync_2", "company": "Direct Cooling Inc", "email": "dc@cooling.com"}])
    assert (uqd_buy / "crm_cache.json").is_file()
    crm_data = json.loads((uqd_buy / "crm_cache.json").read_text(encoding="utf-8"))
    assert any(b["company"] == "Direct Cooling Inc" for b in crm_data)

    # 5. 验证证据链自愈与跨目录安全访问
    uqd_photo = uqd_ev / today / "remote_evidence.png"
    uqd_photo.parent.mkdir(parents=True, exist_ok=True)
    uqd_photo.write_bytes(b"uqd_photo_content")
    # safe_evidence 传入本地丢失但 UQD 归档存在的路径，自动自愈回本地
    healed_url = ft._safe_evidence(f"/ft-evidence/{today}/remote_evidence.png")
    assert healed_url == f"/ft-evidence/{today}/remote_evidence.png"
    assert (ft.EVIDENCE_DIR / today / "remote_evidence.png").is_file()

    # 6. 验证短视频脚本生成同步至 08_短视频脚本与多媒体资产
    job_res = ft.content_prepare({
        "product": "uqd",
        "platform": "tiktok",
        "pipeline_mode": "video_matrix",
    })
    assert job_res["success"] is True
    job_id = job_res["job"]["job_id"]
    job_media_dir = uqd_med / "脚本与发布文案" / job_id
    assert job_media_dir.is_dir()
    assert (job_media_dir / "job.json").is_file()
    assert (job_media_dir / "prompts.json").is_file()
    assert (job_media_dir / "script.json").is_file()

    # 7. 验证交接大档案核心路径指向 06_运行历史与交接档案
    dossier_res = ft.generate_handover_dossier()
    assert dossier_res["success"] is True
    assert dossier_res["dossier_path"].startswith(str(uqd_hist))
    assert Path(dossier_res["dossier_path"]).is_file()

    # 8. 验证 get_ops_loop_status 反映归档状态
    loop_status = ft.get_ops_loop_status()
    assert loop_status["handover_health"]["uqd_archive_synced"] is True
    assert loop_status["handover_health"]["uqd_archive_path"] == str(uqd_root)

