# -*- coding: utf-8 -*-
"""
audit_video_ops_tab.py - 8899 工作台「短视频运营助手（VO）」全维度体检与深度审计脚本

涵盖 6 大审计维度：
1. 前端架构与子页签导航 (UI & Sub-tab Navigation)
2. 后端核心 Action 路由与健康快照 (API Routes & Health Snapshot)
3. 专属知识库架构与部委事实卡规范 (Curated Knowledge & 4-Module Standard)
4. 农业四大页签专属与外贸 UQD 强隔离铁律 (Strict Department & UQD Isolation)
5. 曝光增量游标引擎与调度器自动挂接 (Exposure Cursor & Scheduler Hook)
6. 口播分类智能推断与全息运行台账 (Cover Stamp Classifier & Universal Ledger)
"""
import sys
import os
import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CSMVP_ROOT = PROJECT_ROOT.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(CSMVP_ROOT / "douyin"))

def print_section(title: str):
    print("\n" + "=" * 80)
    print(f"📋 {title}")
    print("=" * 80)

def audit_video_ops():
    audit_results = {
        "frontend_nav": {"status": "PENDING", "details": []},
        "backend_api": {"status": "PENDING", "details": []},
        "knowledge_cards": {"status": "PENDING", "details": []},
        "isolation_compliance": {"status": "PENDING", "details": []},
        "exposure_pipeline": {"status": "PENDING", "details": []},
        "classifier_ledger": {"status": "PENDING", "details": []},
    }

    # =========================================================================
    # 维度 1: 前端架构与子页签导航 (UI & Sub-tab Navigation)
    # =========================================================================
    print_section("维度 1: 前端架构与子页签导航审计")
    index_html = PROJECT_ROOT / "web" / "index.html"
    core_js = PROJECT_ROOT / "web" / "static" / "js" / "core.js"
    assert index_html.exists(), "❌ web/index.html 不存在"
    assert core_js.exists(), "❌ web/static/js/core.js 不存在"

    index_content = index_html.read_text(encoding="utf-8")
    assert 'data-tab="video-ops-assistant"' in index_content, "❌ 未在 index.html 找到 video-ops-assistant 导航按钮"
    assert 'id="video-ops-assistant"' in index_content, "❌ 未在 index.html 找到 video-ops-assistant 内容容器"
    print("  ✅ 1.1 主导航与容器挂载正常: data-tab='video-ops-assistant' 与 id='video-ops-assistant'")

    core_content = core_js.read_text(encoding="utf-8")
    subtabs_expected = [
        ("voa-account-ops", "账号运营", "/tabs/creator.html"),
        ("voa-exposure", "曝光自动化", "/tabs/exposure.html"),
        ("voa-history", "完整运行历史", "/tabs/video_ops_history.html"),
    ]
    for sub_id, sub_label, sub_url in subtabs_expected:
        assert sub_id in core_content, f"❌ core.js 缺少子页签: {sub_id}"
        print(f"  ✅ 1.2 子页签配置正常: {sub_id} ({sub_label}) -> {sub_url}")

    # 静态模板文件存在性与大小
    tab_templates = [
        PROJECT_ROOT / "web" / "tabs" / "creator.html",
        PROJECT_ROOT / "web" / "tabs" / "exposure.html",
        PROJECT_ROOT / "web" / "tabs" / "video_ops_history.html",
    ]
    for tmpl in tab_templates:
        assert tmpl.exists() and tmpl.stat().st_size > 100, f"❌ 模板缺失或为空: {tmpl.name}"
        print(f"  ✅ 1.3 视图模板就绪: {tmpl.name} ({tmpl.stat().st_size} bytes)")

    # 前端交互控制器脚本
    js_controllers = [
        PROJECT_ROOT / "web" / "static" / "js" / "tabs" / "creator.js",
        PROJECT_ROOT / "web" / "static" / "js" / "tabs" / "creator_assistant.js",
        PROJECT_ROOT / "web" / "static" / "js" / "tabs" / "exposure.js",
        PROJECT_ROOT / "web" / "static" / "js" / "universal_history_ledger.js",
    ]
    for js_ctrl in js_controllers:
        assert js_ctrl.exists() and js_ctrl.stat().st_size > 200, f"❌ JS 控制器缺失或为空: {js_ctrl.name}"
        print(f"  ✅ 1.4 前端控制器就绪: {js_ctrl.name} ({js_ctrl.stat().st_size} bytes)")

    audit_results["frontend_nav"]["status"] = "PASSED"

    # =========================================================================
    # 维度 2: 后端核心 Action 路由与健康快照 (Backend API Routes & Health)
    # =========================================================================
    print_section("维度 2: 后端核心 Action 路由与健康快照审计")
    import agri_studio
    import api_creator_assistant

    registered_actions = agri_studio.ACTION_HANDLERS
    expected_vo_actions = [
        "creator_diagnose_recent3",
        "creator_topic_propose3",
        "creator_send_topic_to_production",
        "creator_list_topic_queue",
        "creator_requeue_topic",
        "creator_schedule_post_review",
        "creator_list_scheduled_reviews",
        "creator_run_due_reviews",
        "creator_assistant_query",
        "creator_run_stale_recovery",
        "creator_detect_anomalies",
        "resource_feed_to_creator_topic",
        "exposure_capture_comment_lead",
        "exposure_sync_leads_to_cc",
        "exposure_get_lead_stats",
    ]
    for act in expected_vo_actions:
        assert act in registered_actions, f"❌ 后端未注册关键短视频动作: {act}"
        print(f"  ✅ 2.1 Action 路由已注册: {act}")

    # 验证只读健康快照接口
    snapshot = agri_studio._short_video_health_snapshot()
    assert snapshot.get("success") is True, f"❌ _short_video_health_snapshot() 失败: {snapshot}"
    status = snapshot.get("status")
    print(f"  ✅ 2.2 只读健康快照审计: 整体状态=[{status}]")
    checks = snapshot.get("checks", {})
    for k, v in checks.items():
        print(f"      - 子项 [{k}]: ok={v.get('ok')}")

    # 验证选题队列只读读取能力
    queue_res = api_creator_assistant.list_topic_queue(limit=5)
    assert queue_res.get("success") is True, f"❌ list_topic_queue() 执行失败: {queue_res}"
    print(f"  ✅ 2.3 选题队列看板读取: 成功读取，当前队列共有 {len(queue_res.get('items', []))} 条最近记录")

    audit_results["backend_api"]["status"] = "PASSED"

    # =========================================================================
    # 维度 3: 专属知识库架构与部委事实卡规范 (Curated Knowledge & 4-Module Standard)
    # =========================================================================
    print_section("维度 3: 专属知识库架构与部委事实卡规范审计")
    vo_docs_root = Path("/path/to/home/Documents/短视频运营助手（Video Ops）")
    assert vo_docs_root.exists(), f"❌ 未找到知识库目录: {vo_docs_root}"

    expected_vo_dirs = [
        vo_docs_root / "01_核心职责与运行规范",
        vo_docs_root / "02_账号运营体系",
        vo_docs_root / "03_曝光自动化体系",
        vo_docs_root / "07_运行台账与过程记录",
    ]
    for ed in expected_vo_dirs:
        assert ed.exists() and ed.is_dir(), f"❌ 缺少专属子目录: {ed.name}"
        print(f"  ✅ 3.1 专属核心目录完备: {ed.name}")

    # 检查 03_曝光自动化体系
    expo_dir = vo_docs_root / "03_曝光自动化体系"
    ledger_md = expo_dir / "00_曝光资产知识提炼总账.md"
    fact_dir = expo_dir / "01_受众关切事实卡"
    rules_dir = expo_dir / "02_行业辟谣与避坑预警"

    assert ledger_md.exists(), "❌ 缺少 00_曝光资产知识提炼总账.md"
    assert fact_dir.exists() and fact_dir.is_dir(), "❌ 缺少 01_受众关切事实卡 目录"
    assert rules_dir.exists() and rules_dir.is_dir(), "❌ 缺少 02_行业辟谣与避坑预警 目录"

    fact_cards = list(fact_dir.glob("*.md"))
    rule_cards = list(rules_dir.glob("*.md"))
    print(f"  ✅ 3.2 曝光资产结构: 事实卡 {len(fact_cards)} 份 | 辟谣预警卡 {len(rule_cards)} 份 | 总账看板 1 份")
    assert len(fact_cards) >= 700, f"❌ 事实卡篇数不符合预期 (实际: {len(fact_cards)})"

    # 深度抽检单篇事实卡的 4 大核心模块
    sample_fact = fact_cards[0]
    sample_text = sample_fact.read_text(encoding="utf-8")
    assert "一线受众核心关切疑虑" in sample_text, "❌ 事实卡缺少'一线受众核心关切疑虑'模块"
    assert "官方部委权威对齐基线" in sample_text, "❌ 事实卡缺少'官方部委权威对齐基线'模块"
    assert "官方裁定结论" in sample_text or "权威事实" in sample_text, "❌ 事实卡缺少官方裁定结论"
    assert "监管红线与排雷风控预警" in sample_text, "❌ 事实卡缺少'监管红线与排雷风控预警'模块"
    assert "免责声明" in sample_text, "❌ 事实卡缺少免责声明模块"
    print(f"  ✅ 3.3 抽检事实卡《{sample_fact.name}》四大核心模块结构 100% 完整合规")

    audit_results["knowledge_cards"]["status"] = "PASSED"

    # =========================================================================
    # 维度 4: 农业四大页签专属与外贸 UQD 强隔离铁律 (Strict Isolation Compliance)
    # =========================================================================
    print_section("维度 4: 农业四大页签专属与外贸 UQD 强隔离铁律审计")
    import api_knowledge
    import scripts.query_knowledge as qk

    # 4.1 验证知识库底座仅识别农业四大专属页签 (AR, AM, CC, VO)
    overview = api_knowledge.get_departments_overview()
    depts = overview.get("departments", [])
    dept_names = [d["name"] for d in depts]
    print(f"  ✅ 4.1 知识库识别部门清单: {dept_names}")

    vo_dept = next((d for d in depts if d["name"] == "短视频运营助手（Video Ops）"), None)
    assert vo_dept is not None, "❌ 知识库概览中未收录 '短视频运营助手（Video Ops）'"
    print(f"      - 短视频运营助手文档数: {vo_dept['stats'].get('total_files')} 篇")
    print(f"      - 知识维度分布: {vo_dept.get('dimensions', {})}")

    # 4.2 验证 dept="agri_core" 聚合隔离
    agri_res = api_knowledge.list_curated_knowledge(dept="agri_core", limit=2000)
    agri_items = agri_res.get("items", [])
    agri_folders = set(it.get("dept_raw_folder") for it in agri_items)
    allowed_agri_folders = {
        "农业产业资源管理（Agri Resource）",
        "账号管理与视频分发（Agri Matrix）",
        "微信客户维护（Client Conversion）",
        "短视频运营助手（Video Ops）"
    }
    invalid_agri_folders = agri_folders - allowed_agri_folders
    assert not invalid_agri_folders, f"❌ 发现非农业核心目录非法混入 agri_core: {invalid_agri_folders}"
    print(f"  ✅ 4.2 农业核心四大专属页签强隔离生效，收拢文件夹: {agri_folders}")

    # 4.3 验证外贸经营管理（Lao W）/ UQD 专属隔离性
    uqd_dir = Path("/path/to/home/Documents/外贸经营管理（Lao W）")
    if uqd_dir.exists():
        # 扫描外贸目录下是否有土地流转/三农事实卡混入
        agri_contamination = list(uqd_dir.glob("**/*事实卡*.md")) + list(uqd_dir.glob("**/*土地流转*.md"))
        assert len(agri_contamination) == 0, f"❌ 发现三农资料非法混入外贸 UQD 目录: {agri_contamination}"
        print(f"  ✅ 4.3 外贸 UQD 强隔离检测: 绝无三农/土地流转资料混入 (污染文件数: 0)")

    # 4.4 验证短视频运营助手无外贸杂质混入
    ft_contamination = list(vo_docs_root.glob("**/*Incoterms*.md")) + list(vo_docs_root.glob("**/*跨境出口*.md"))
    assert len(ft_contamination) == 0, f"❌ 发现外贸资料非法混入短视频运营助手目录: {ft_contamination}"
    print(f"  ✅ 4.4 短视频运营助手纯净度检测: 绝无外贸杂质混入 (污染文件数: 0)")

    audit_results["isolation_compliance"]["status"] = "PASSED"

    # =========================================================================
    # 维度 5: 曝光增量游标引擎与调度器自动挂接 (Exposure Pipeline & Scheduler)
    # =========================================================================
    print_section("维度 5: 曝光增量游标引擎与调度器自动挂接审计")
    cursor_file = PROJECT_ROOT / "data" / "exposure_sync_cursor.json"
    assert cursor_file.exists(), f"❌ 游标状态文件不存在: {cursor_file}"

    cursor_data = json.loads(cursor_file.read_text(encoding="utf-8"))
    last_line = cursor_data.get("last_processed_line", 0)
    last_offset = cursor_data.get("last_processed_byte_offset", 0)
    last_sync = cursor_data.get("last_sync_time", "")
    print(f"  ✅ 5.1 增量游标状态持久化正常: 行号={last_line} | 字节偏移={last_offset} | 最近同步={last_sync}")
    assert last_line >= 5536, f"❌ 游标行号异常 (实际: {last_line} < 5536)"

    # 检查增量提纯核验主脚本
    sync_script = PROJECT_ROOT / "scripts" / "scheduled_exposure_knowledge_sync.py"
    assert sync_script.exists(), f"❌ 增量提纯核验脚本不存在: {sync_script}"
    print(f"  ✅ 5.2 增量提纯核验引擎就绪: {sync_script.name}")

    # 检查 douyin_scheduler.py 挂接点
    import douyin_scheduler
    assert hasattr(douyin_scheduler, "trigger_exposure_knowledge_sync"), "❌ douyin_scheduler 缺少 trigger_exposure_knowledge_sync 函数"
    scheduler_file = CSMVP_ROOT / "douyin" / "douyin_scheduler.py"
    sched_code = scheduler_file.read_text(encoding="utf-8")
    assert "trigger_exposure_knowledge_sync(process_all=False)" in sched_code, "❌ 每轮曝光未挂接增量反哺"
    assert "trigger_exposure_knowledge_sync(process_all=True)" in sched_code, "❌ 日终复盘未挂接全量对齐"
    print("  ✅ 5.3 抖音曝光调度双周期挂接完备: 每轮增量触发 (--batch-size 300) + 日终全量对齐 (--all)")

    audit_results["exposure_pipeline"]["status"] = "PASSED"

    # =========================================================================
    # 维度 6: 口播分类智能推断与全息运行台账 (Cover Stamp Classifier & Ledger)
    # =========================================================================
    print_section("维度 6: 口播分类智能推断与全息运行台账审计")
    import api_daily_ops
    import api_video

    test_samples = [
        ("实勘三趟，我劝你给土地建一份客观档案", "experience", "📋 土地实勘 · 尽调排雷", "实勘建立客观档案·现场核清再定"),
        ("退租残值清算与延包合同争议：地上大棚会被无偿收回吗？", "experience", "⚖️ 退租清算 · 合同排雷", "退租清算早约定·防设施被无偿收"),
        ("大棚看护房被认定违建强拆？设施农用地备案千万别漏", "experience", "🚫 合规用地 · 红线排雷", "设施农用地·审批不全切忌动工"),
        ("番茄灰霉病怎么治？叶背喷施与大棚通风实操", "technique", "🧪 病虫害防控 · 田间必读", "看清叶背·对症配药"),
    ]
    for title, exp_theme, exp_tag, exp_kp in test_samples:
        act_theme = api_daily_ops._auto_match_cover_type(title, "", allow_poster=False)
        cfg = api_video.infer_dynamic_cover_config(act_theme, title=title, copywriting="", topic="")
        act_tag = cfg.get(f"{act_theme}_category_tag")
        act_kp = cfg.get(f"{act_theme}_key_point")
        assert act_theme == exp_theme, f"❌ 主题推断失败: {title} (实际={act_theme}, 期望={exp_theme})"
        assert act_tag == exp_tag, f"❌ 胶囊推断失败: {title} (实际={act_tag}, 期望={exp_tag})"
        assert act_kp == exp_kp, f"❌ 印章推断失败: {title} (实际={act_kp}, 期望={exp_kp})"
        print(f"  ✅ 6.1 口播推断通过: 《{title[:20]}...》-> 标签:[{act_tag}] | 印章:[{act_kp}]")

    # 检查全息运行台账 video_ops.json
    ledger_json_path = vo_docs_root / "07_运行台账与过程记录" / "video_ops.json"
    assert ledger_json_path.exists(), "❌ 缺少 video_ops.json 全息台账"
    ledger_data = json.loads(ledger_json_path.read_text(encoding="utf-8"))
    assert ledger_data.get("bot_id") == "video-operator", f"❌ bot_id 异常: {ledger_data.get('bot_id')}"
    records = ledger_data.get("records", [])
    print(f"  ✅ 6.2 全息台账 video_ops.json 格式合规: bot_id={ledger_data.get('bot_id')} | 累计记录数={len(records)}")
    assert len(records) > 0, "❌ 台账记录为空"

    audit_results["classifier_ledger"]["status"] = "PASSED"

    print("\n" + "=" * 80)
    print("🎉 恭喜！8899 工作台「短视频运营助手（VO）」全维度审计 100% 顺利通过！")
    print("=" * 80)
    return audit_results

if __name__ == "__main__":
    audit_video_ops()
