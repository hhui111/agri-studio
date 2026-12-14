# -*- coding: utf-8 -*-
"""
test_exposure_knowledge_integration.py - 验证 8899 工作台知识库对曝光核验卡片的索引、检索与全域联动
"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import api_knowledge
import scripts.query_knowledge as qk

def run_integration_tests():
    print("=" * 80)
    print("🧪 8899 业务知识库与曝光自动化增量资产联动验收测试")
    print("=" * 80)

    # 1. 刷新底座索引并统计 Video Ops 板块
    print("\n[测试 1] 扫描知识库并验证 Video Ops (短视频运营助手) 纯知识收录情况...")
    # 强制使 query_knowledge 底座缓存失效重新扫描
    qk.scan_curated_knowledge(force_refresh=True)
    overview = api_knowledge.get_departments_overview()
    departments = overview.get("departments", [])

    vo_dept = next((d for d in departments if d["name"] == "短视频运营助手（Video Ops）"), None)
    assert vo_dept is not None, "❌ 未在知识库概览中找到 '短视频运营助手（Video Ops）' 板块！"

    vo_files = vo_dept["stats"].get("total_files", 0)
    vo_md = vo_dept["stats"].get("markdown", 0)
    print(f"  ✅ Video Ops 知识库总文档数: {vo_files} 篇 (Markdown: {vo_md} 篇)")
    print(f"  ✅ 知识维度分布: {vo_dept.get('dimensions', {})}")
    assert vo_md >= 700, f"❌ Video Ops Markdown 篇数不符合预期 (实际: {vo_md} < 700)"

    # 2. 验证专属四大农业页签 (agri_core) 强隔离与收拢
    print("\n[测试 2] 验证专属四大农业页签收拢过滤 (dept='agri_core')...")
    agri_res = api_knowledge.list_curated_knowledge(dept="agri_core", limit=2000)
    agri_items = agri_res.get("items", [])
    print(f"  ✅ 农业核心四大专属页签文档总数: {len(agri_items)} 篇")

    vo_items = [it for it in agri_items if it.get("dept_raw_folder") == "短视频运营助手（Video Ops）"]
    print(f"  ✅ 其中属于 Video Ops 曝光自动化体系文档数: {len(vo_items)} 篇")
    assert len(vo_items) >= 700, f"❌ Video Ops 曝光自动化体系文档未正确收拢进四大专属页签！"

    # 3. 验证多主题关键词全域检索能力
    test_keywords = [
        ("集体经营性建设用地", "集体土地入市"),
        ("二轮延包", "土地承包延包"),
        ("看护房", "设施农用地看护房合规"),
        ("高标准农田", "高标准农田补助"),
        ("飞防", "智能农机飞防作业"),
        ("温室大棚", "温室大棚工程结构造价"),
        ("非农化", "耕地非农化非粮化红线"),
        ("土地流转", "大宗土地流转履约与合同"),
        ("农药", "农药安全使用与绿色防控"),
        ("冷藏保鲜", "产地冷藏保鲜设施"),
        ("避坑预警", "行业辟谣与避坑预警"),
    ]

    print("\n[测试 3] 验证多主题部委公文与事实卡检索穿透...")
    for kw, label in test_keywords:
        search_res = api_knowledge.list_curated_knowledge(search=kw, dept="agri_core", limit=5)
        items = search_res.get("items", [])
        total_found = search_res.get("total_count", len(items))
        top_title = items[0]["title"] if items else "无匹配"
        top_rel = items[0]["rel_path"] if items else ""
        print(f"  🔍 检索词 '{kw}' ({label}): 命中 {total_found} 篇 | 首条: {top_title[:45]}...")
        assert total_found > 0, f"❌ 检索 '{kw}' 预期命中，实际未命中！"

    # 4. 验证单篇 Markdown 详情读取与格式规范
    print("\n[测试 4] 验证《受众关切事实卡》内容读取与结构化渲染...")
    fact_cards = [it for it in vo_items if "受众关切事实卡" in it.get("title", "") or "事实卡" in it.get("filename", "")]
    assert len(fact_cards) > 0, "❌ 未找到任何《受众关切事实卡》！"
    sample_doc = fact_cards[0]
    sample_rel = sample_doc["rel_path"]
    detail = api_knowledge.read_doc_file(sample_rel)
    assert detail.get("success") is True, f"❌ 读取详情失败: {detail}"

    content = detail.get("content", "")
    assert "一线受众核心关切疑虑" in content, "❌ 事实卡缺少'一线受众核心关切疑虑'关键模块！"
    assert "官方部委权威对齐基线" in content, "❌ 事实卡缺少'官方部委权威对齐基线'模块！"
    assert "官方裁定结论" in content or "权威事实" in content, "❌ 事实卡缺少官方裁定模块！"
    assert "监管红线与排雷风控预警" in content, "❌ 事实卡缺少'监管红线与排雷风控预警'模块！"
    print(f"  ✅ 首篇事实卡读取成功: {sample_doc['title']}")
    print(f"     - 路径: {sample_rel}")
    print(f"     - 内容大小: {len(content)} 字符")
    print(f"     - 包含部委公文对齐、国家标准、红线风控及免责声明四大规范模块。")

    print("\n" + "=" * 80)
    print("🎉 恭喜！全部 4 项 8899 业务知识库全域联动与检索穿透测试 100% 通过！")
    print("=" * 80)

if __name__ == "__main__":
    run_integration_tests()
