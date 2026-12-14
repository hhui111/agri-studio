#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""视频情报流水线 MVP 回归测试：曝光全文 -> 提炼复核 -> 本地证据库 -> 飞书发布门禁 -> 8899 接入。"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import api_feishu
import api_intelligence

ROOT = Path(__file__).resolve().parent.parent


def assert_true(expr, msg):
    if not expr:
        raise AssertionError(msg)


def sample_record(**overrides):
    base = {
        "platform": "douyin",
        "account": "🎵 抖音1（测试账号）",
        "author": "低粉农业号",
        "title": "300亩土地流转，交通方便，适合做蔬菜基地 #三农 #土地流转",
        "asr_text": "这块地一共三百亩，离高速口很近，水电路都通，适合做蔬菜基地或者农产品供应链仓。租金可以面谈。",
        "visible_text": "300亩土地流转 交通方便 水电路齐全",
        "ocr_text": "联系电话已打码",
        "actions": "like、collect、comment",
        "timestamp": 1782225000,
    }
    base.update(overrides)
    return base


def test_intelligence_extracts_structured_asset_with_evidence_and_scores():
    card = api_intelligence.build_intelligence_card(sample_record())
    assert_true(card["summary"], "必须生成摘要")
    assert_true(card["content_type"] in {"土地流转", "农产品电商", "农业技术", "同行竞品", "其他"}, "内容类型必须规范")
    assert_true(card["business_value_score"] >= 70, "土地流转强相关内容应有较高商业价值分")
    assert_true(card["review_status"] in {"auto_pass", "need_human", "rejected"}, "复核状态必须规范")
    assert_true(card["evidence_refs"], "提炼结果必须带证据引用，防止模型胡编")
    assert_true("300" in json.dumps(card, ensure_ascii=False) or "三百" in json.dumps(card, ensure_ascii=False), "关键面积信息应被保留")
    assert_true(card.get("topic_text") == "#三农 #土地流转", "情报标题列必须可展示标题中的话题")
    assert_true(card.get("asr_clean_text", "").startswith("这块地一共"), "ASR清洗全文必须优先保存真实音频ASR，而不是短摘要")


def test_low_quality_or_unrelated_content_is_not_auto_passed():
    card = api_intelligence.build_intelligence_card(sample_record(
        title="搞笑段子合集",
        asr_text="哈哈哈哈今天打游戏太好玩了，兄弟们点个赞。",
        visible_text="",
        ocr_text="",
        actions="仅浏览",
    ))
    assert_true(card["business_value_score"] < 60, "无关内容必须降权")
    assert_true(card["review_status"] != "auto_pass", "无关内容不能自动进入正式知识库")


def test_store_idempotency_and_status_flow():
    with tempfile.TemporaryDirectory() as td:
        os.environ["AGRI_INTELLIGENCE_ROOT"] = td
        store = api_intelligence.IntelligenceStore(Path(td))
        first = store.create_job("process_exposure", {"date": "2026-06-23"}, idempotency_key="process:20260623")
        second = store.create_job("process_exposure", {"date": "2026-06-23"}, idempotency_key="process:20260623")
        assert_true(first["job_id"] == second["job_id"], "同一 idempotency_key 必须复用原任务，不能重复入队")
        assert_true(second["deduped"] is True, "重复入队必须显式标记 deduped")
        store.update_job(first["job_id"], "completed", result={"ok": True})
        got = store.get_job(first["job_id"])
        assert_true(got["status"] == "completed", "任务状态必须持久化")


def test_feishu_publish_gate_blocks_debug_and_unreviewed_artifacts():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        store = api_intelligence.IntelligenceStore(root)
        staging = root / "staging" / "ocr" / "debug.md"
        staging.parent.mkdir(parents=True, exist_ok=True)
        staging.write_text("debug ocr", encoding="utf-8")
        blocked = store.register_artifact("job_x", "debug_ocr", staging, publishable=False, reviewed=False)
        decision = api_intelligence.validate_feishu_publish_artifact(blocked)
        assert_true(decision["success"] is False and decision["error_code"] == "ARTIFACT_NOT_PUBLISHABLE", "debug/staging 产物必须禁止发飞书")

        final = root / "final" / "reports" / "daily.md"
        final.parent.mkdir(parents=True, exist_ok=True)
        final.write_text("# final", encoding="utf-8")
        unreviewed = store.register_artifact("job_y", "daily_report", final, publishable=True, reviewed=False)
        decision2 = api_intelligence.validate_feishu_publish_artifact(unreviewed)
        assert_true(decision2["success"] is False and decision2["error_code"] == "ARTIFACT_REVIEW_REQUIRED", "未审核正式产物也不能直接发飞书")

        reviewed = dict(unreviewed)
        reviewed["reviewed"] = True
        decision3 = api_intelligence.validate_feishu_publish_artifact(reviewed)
        assert_true(decision3["success"] is True, "final/reports 下已审核日报应允许进入飞书发布队列")


def test_action_process_exposure_is_idempotent_and_does_not_duplicate_artifacts():
    with tempfile.TemporaryDirectory() as td:
        old_root = os.environ.get("AGRI_INTELLIGENCE_ROOT")
        os.environ["AGRI_INTELLIGENCE_ROOT"] = td
        try:
            body = {"idempotency_key": "same-day-key", "records": [sample_record()]}
            first = api_intelligence.action_process_exposure(body, records=body["records"])
            second = api_intelligence.action_process_exposure(body, records=body["records"])
            store = api_intelligence.IntelligenceStore(Path(td))
            artifacts = store.list_artifacts(20)
            assert_true(first["success"] is True and second["success"] is True, "重复处理也必须返回成功")
            assert_true(first["job_id"] == second["job_id"], "重复处理必须复用同一 job_id")
            assert_true(len(artifacts) == 1, "重复提交同一 idempotency_key 不能重复生成待发布产物")
        finally:
            if old_root is None:
                os.environ.pop("AGRI_INTELLIGENCE_ROOT", None)
            else:
                os.environ["AGRI_INTELLIGENCE_ROOT"] = old_root


def test_feishu_local_reports_include_exposure_final_reports():
    with tempfile.TemporaryDirectory() as td:
        old_kb = api_feishu.KNOWLEDGEBASE_DIR
        old_final = api_feishu.AGRI_PIPELINE_FINAL_DIR
        try:
            api_feishu.KNOWLEDGEBASE_DIR = Path(td) / "knowledgebase"
            api_feishu.AGRI_PIPELINE_FINAL_DIR = Path(td) / "agri_pipeline" / "final"
            api_feishu.KNOWLEDGEBASE_DIR.mkdir(parents=True, exist_ok=True)
            report = api_feishu.AGRI_PIPELINE_FINAL_DIR / "reports" / "exposure_daily.md"
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text("# exposure final", encoding="utf-8")
            reports = api_feishu.list_local_reports()
            assert_true(any(r.get("source") == "exposure_intelligence_final" and r.get("path") == str(report) for r in reports), "飞书知识库页签必须扫描曝光情报 final 报告")
            read = api_feishu.read_local_report_result(str(report))
            assert_true(read.get("success") is True and "exposure final" in read.get("content", ""), "曝光情报 final 报告必须可预览/同步")
        finally:
            api_feishu.KNOWLEDGEBASE_DIR = old_kb
            api_feishu.AGRI_PIPELINE_FINAL_DIR = old_final


def test_reviewed_artifact_publishes_to_real_feishu_sync_wrapper():
    with tempfile.TemporaryDirectory() as td:
        old_root = os.environ.get("AGRI_INTELLIGENCE_ROOT")
        os.environ["AGRI_INTELLIGENCE_ROOT"] = td
        try:
            root = Path(td)
            store = api_intelligence.IntelligenceStore(root)
            report = root / "final" / "reports" / "daily.md"
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text("# reviewed final", encoding="utf-8")
            artifact = store.register_artifact("job_pub", "daily_report", report, publishable=True, reviewed=True)
            with patch.object(api_intelligence.api_feishu, "sync_file_to_wiki", return_value=(True, "doc_test_token")) as mocked:
                res = api_intelligence.action_publish_feishu({"artifact_id": artifact["artifact_id"], "title": "曝光情报日报", "space_id": "space_test"})
            assert_true(res.get("success") is True and res.get("doc_token") == "doc_test_token", "已审核 final 产物必须真实调用飞书同步 wrapper")
            mocked.assert_called_once()
            called_path = mocked.call_args.args[0]
            assert_true(str(report.resolve()) == str(Path(called_path).resolve()), "同步飞书必须使用 final 报告真实路径")
        finally:
            if old_root is None:
                os.environ.pop("AGRI_INTELLIGENCE_ROOT", None)
            else:
                os.environ["AGRI_INTELLIGENCE_ROOT"] = old_root


def test_process_exposure_default_key_changes_when_same_day_records_change():
    with tempfile.TemporaryDirectory() as td:
        old_root = os.environ.get("AGRI_INTELLIGENCE_ROOT")
        os.environ["AGRI_INTELLIGENCE_ROOT"] = td
        try:
            first = api_intelligence.action_process_exposure({}, records=[sample_record(title="第一条300亩土地流转")])
            second = api_intelligence.action_process_exposure({}, records=[
                sample_record(title="第一条300亩土地流转"),
                sample_record(title="第二条大棚种植技术", asr_text="大棚种植番茄要注意水肥管理和病虫害防治，适合形成农技教程素材。"),
            ])
            assert_true(first.get("success") and second.get("success"), "两次处理都应成功")
            assert_true(first.get("job_id") != second.get("job_id"), "同日新增曝光记录后默认幂等 key 必须变化，不能复用早上的 completed job")
            assert_true(second.get("processed") == 2, "新增记录必须进入本次情报处理")
        finally:
            if old_root is None:
                os.environ.pop("AGRI_INTELLIGENCE_ROOT", None)
            else:
                os.environ["AGRI_INTELLIGENCE_ROOT"] = old_root


def test_wechat_visible_ocr_cannot_be_treated_as_full_audio_asr():
    card = api_intelligence.build_intelligence_card(sample_record(
        platform="wechat_channels",
        account="💚 视频号1（测试账号）",
        title="260亩土地流转适合做蔬菜基地",
        asr_text="",
        visible_asr_text="260亩土地流转适合做蔬菜基地，水电路齐全。",
        audio_asr_status="asr_skipped",
        asr_source_type="visible_text_extracted",
    ))
    assert_true(card.get("full_transcript_available") is False, "视频号 visible/OCR 不能被标记为真实音频全文")
    assert_true(card.get("transcript_source") != "audio_asr", "视频号 visible/OCR 不能作为 audio_asr 来源")
    assert_true(card.get("review_status") != "auto_pass", "没有真实音频全文的视频号资产不能自动通过")


def test_publish_rejects_changed_artifact_after_review():
    with tempfile.TemporaryDirectory() as td:
        old_root = os.environ.get("AGRI_INTELLIGENCE_ROOT")
        os.environ["AGRI_INTELLIGENCE_ROOT"] = td
        try:
            root = Path(td)
            store = api_intelligence.IntelligenceStore(root)
            report = root / "final" / "reports" / "daily.md"
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text("# reviewed final v1", encoding="utf-8")
            artifact = store.register_artifact("job_pub", "daily_report", report, publishable=True, reviewed=True)
            report.write_text("# reviewed final v2 changed after review", encoding="utf-8")
            with patch.object(api_intelligence.api_feishu, "sync_file_to_wiki", return_value=(True, "doc_should_not_call")) as mocked:
                res = api_intelligence.action_publish_feishu({"artifact_id": artifact["artifact_id"], "title": "曝光情报日报", "space_id": "space_test"})
            assert_true(res.get("success") is False and res.get("error_code") == "ARTIFACT_CHANGED_AFTER_REVIEW", "审核后文件变更必须拒绝发布并要求重新审核")
            mocked.assert_not_called()
        finally:
            if old_root is None:
                os.environ.pop("AGRI_INTELLIGENCE_ROOT", None)
            else:
                os.environ["AGRI_INTELLIGENCE_ROOT"] = old_root


def test_frontend_uses_independent_artifact_panel_not_same_artifact_per_asset_row():
    knowledge_html = (ROOT / "web" / "tabs" / "knowledge.html").read_text(encoding="utf-8")
    exposure_js = (ROOT / "web" / "static" / "js" / "tabs" / "exposure.js").read_text(encoding="utf-8")
    assert_true("videoIntelligenceArtifactList" in knowledge_html, "飞书知识库情报面板必须有独立 final 产物区")
    assert_true("function renderExposureArtifactList" in exposure_js, "前端必须单独渲染 final 产物列表")
    assert_true("firstPublishableArtifact" not in exposure_js, "不能把第一个 artifact 绑定到所有资产行")


def test_sync_file_to_wiki_validates_title_space_and_credentials_before_network():
    with tempfile.TemporaryDirectory() as td:
        old_kb = api_feishu.KNOWLEDGEBASE_DIR
        old_final = api_feishu.AGRI_PIPELINE_FINAL_DIR
        old_id = os.environ.pop("FEISHU_APP_ID", None)
        old_secret = os.environ.pop("FEISHU_APP_SECRET", None)
        try:
            api_feishu.KNOWLEDGEBASE_DIR = Path(td) / "knowledgebase"
            api_feishu.AGRI_PIPELINE_FINAL_DIR = Path(td) / "agri_pipeline" / "final"
            report = api_feishu.AGRI_PIPELINE_FINAL_DIR / "reports" / "daily.md"
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text("# final", encoding="utf-8")
            ok, msg = api_feishu.sync_file_to_wiki(str(report), "", "space_test")
            assert_true(ok is False and "FEISHU_TITLE_REQUIRED" in str(msg), "空标题必须在请求飞书前拒绝")
            ok2, msg2 = api_feishu.sync_file_to_wiki(str(report), "标题", "")
            assert_true(ok2 is False and "FEISHU_SPACE_REQUIRED" in str(msg2), "空 space_id 必须在请求飞书前拒绝")
            ok3, msg3 = api_feishu.sync_file_to_wiki(str(report), "标题", "space_test")
            assert_true(ok3 is False and "FEISHU_CREDENTIAL_MISSING" in str(msg3), "飞书凭证缺失必须结构化提示")
        finally:
            api_feishu.KNOWLEDGEBASE_DIR = old_kb
            api_feishu.AGRI_PIPELINE_FINAL_DIR = old_final
            if old_id is not None:
                os.environ["FEISHU_APP_ID"] = old_id
            if old_secret is not None:
                os.environ["FEISHU_APP_SECRET"] = old_secret


def test_8899_routes_and_frontend_panel_are_wired():
    agri_src = (ROOT / "agri_studio.py").read_text(encoding="utf-8")
    exposure_html = (ROOT / "web" / "tabs" / "exposure.html").read_text(encoding="utf-8")
    knowledge_html = (ROOT / "web" / "tabs" / "knowledge.html").read_text(encoding="utf-8")
    exposure_js = (ROOT / "web" / "static" / "js" / "tabs" / "exposure.js").read_text(encoding="utf-8")
    for action in [
        "intelligence_process_exposure",
        "intelligence_list_jobs",
        "intelligence_list_assets",
        "intelligence_review_artifact",
        "intelligence_publish_feishu",
    ]:
        assert_true(f'action == "{action}"' in agri_src, f"agri_studio.py 必须接入 action: {action}")
    assert_true("video-intelligence-panel" not in exposure_html, "曝光页不再展示视频情报入库面板")
    assert_true("video-intelligence-panel" in knowledge_html, "飞书知识库页必须出现视频情报入库面板")
    assert_true(knowledge_html.index("video-intelligence-panel") < knowledge_html.index("飞书 Wiki 知识空间配置"), "视频情报入库面板必须位于空间配置模块上方")
    assert_true("loadVideoIntelligenceDashboard" in exposure_js, "前端必须有情报面板刷新函数")
    assert_true("intelligence_process_exposure" in exposure_js, "前端必须能触发曝光内容情报处理")


def main():
    test_intelligence_extracts_structured_asset_with_evidence_and_scores()
    test_low_quality_or_unrelated_content_is_not_auto_passed()
    test_store_idempotency_and_status_flow()
    test_feishu_publish_gate_blocks_debug_and_unreviewed_artifacts()
    test_action_process_exposure_is_idempotent_and_does_not_duplicate_artifacts()
    test_feishu_local_reports_include_exposure_final_reports()
    test_reviewed_artifact_publishes_to_real_feishu_sync_wrapper()
    test_process_exposure_default_key_changes_when_same_day_records_change()
    test_wechat_visible_ocr_cannot_be_treated_as_full_audio_asr()
    test_publish_rejects_changed_artifact_after_review()
    test_frontend_uses_independent_artifact_panel_not_same_artifact_per_asset_row()
    test_sync_file_to_wiki_validates_title_space_and_credentials_before_network()
    test_8899_routes_and_frontend_panel_are_wired()
    print("OK: intelligence pipeline MVP regressions passed")


if __name__ == "__main__":
    main()
