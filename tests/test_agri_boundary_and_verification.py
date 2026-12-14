#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_agri_boundary_and_verification.py - 农业四大页签专属边界与门禁核验端到端自动化测试
========================================================================================
验证重点：
1. 铁律收口：农业资源 100% 仅限四大专属页签（AR / AM / CC / VO），外贸、得到课程、劳务工程 0 泄露；
2. 外贸隔离：UQD 资料目录专属于外贸出海，与国内农业零交叉；
3. 门禁阻断：抖音原始未核验数据严禁直接发布，无部委依据的线索 100% 隔离阻断；
4. 闭环可用：真实资产六阶段透视与 AI 四维矩阵排产全部具备合规文号与水印角标；
5. 镜像就绪：Google Drive 本地同步镜像链路与配置健康就绪。
"""

import os
import sys
import json
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import api_knowledge
import scripts.query_knowledge as qk
import topic_series_engine as tse
import api_daily_ops as ado
import api_resource_management as arm


class TestAgriBoundaryAndVerification(unittest.TestCase):

    def test_01_agri_core_departments_definition(self):
        """【铁律验证】农业核心专属板块白名单必须且仅包含四大页签专属文件夹"""
        expected_four_tabs = [
            "农业产业资源管理（Agri Resource）",  # 📦 AR
            "账号管理与视频分发（Agri Matrix）",  # 🎬 AM
            "微信客户维护（Client Conversion）",   # 🤝 CC
            "短视频运营助手（Video Ops）",          # 📺 VO
        ]
        self.assertEqual(len(qk.AGRI_CORE_DEPARTMENTS), 4)
        for dept in expected_four_tabs:
            self.assertIn(dept, qk.AGRI_CORE_DEPARTMENTS)

    def test_02_pure_agri_knowledge_boundary_isolation(self):
        """【物理收口】调用 dept='agri_core' 时，必须 100% 纯净收口，非农目录 0 命中"""
        res = api_knowledge.list_curated_knowledge(dept="agri_core", limit=5000)
        items = res.get("items", [])
        self.assertGreater(len(items), 0, "四大专属页签下应有精选知识文档")

        for item in items:
            raw_folder = item.get("dept_raw_folder", "")
            self.assertIn(
                raw_folder,
                qk.AGRI_CORE_DEPARTMENTS,
                f"发现非农业核心目录泄露至农业资源库: {raw_folder} - {item.get('filename')}"
            )

            # 严格禁止外贸/得到课程/劳务预算混入
            self.assertNotIn("外贸", item.get("department", ""))
            self.assertNotIn("Lao W", raw_folder)
            self.assertNotIn("得到课程", raw_folder)
            self.assertNotIn("Labor Budget", raw_folder)
            self.assertNotIn("Short Drama", raw_folder)

    def test_03_uqd_foreign_trade_strictly_isolated(self):
        """【红线防范】UQD 外贸专属资料严禁在农业核心查询中出现"""
        res = api_knowledge.list_curated_knowledge(dept="agri_core", search="uqd", limit=100)
        items = res.get("items", [])
        self.assertEqual(len(items), 0, "农业核心检索中严禁出现任何 UQD 外贸资料！")

    def test_04_douyin_raw_leads_gatekeeper_enforcement(self):
        """【门禁机制】检验抖音清洗与部委公文比对管道的阻断有效性"""
        registry_file = ROOT_DIR / "knowledgebase" / "02_content_intelligence" / "verified_knowledge_registry.json"
        self.assertTrue(registry_file.exists(), "门禁注册表文件必须存在")

        with registry_file.open("r", encoding="utf-8") as f:
            registry = json.load(f)

        # 检验门禁准入卡片均携带部委文号及 publishable=True
        verified_sample = registry.get("verified_sample", [])
        self.assertGreater(len(verified_sample), 0, "应有通过部委文号比对的受众关切卡")
        for card in verified_sample:
            self.assertTrue(card.get("publishable"), "入选卡片必须标记 publishable=True")
            self.assertEqual(card.get("verification_status"), "tier_s_verified")
            self.assertTrue(card.get("policy_doc_no") or card.get("standard_no"), "必须具备部委红头文件或国标编号")
            self.assertTrue(card.get("source_watermark"), "必须具备官方权威水印角标")

        # 检验辟谣卡与隔离卡严禁标记为 publishable=True
        myths_sample = registry.get("myths_sample", [])
        for myth in myths_sample:
            self.assertFalse(myth.get("publishable"), "行业辟谣卡绝不能作为正面言论直接发布")
            self.assertEqual(myth.get("verification_status"), "debunked_pitfall")

    def test_05_production_engine_watermark_and_evidence(self):
        """【闭环排产】检验日更排产生成的每一条任务均具备防虚构水印与权威依据"""
        profiles = arm.list_profiles()
        rows, sel_res, sel_hotspots, plan_meta = ado._build_daily_rows(
            videos=[],
            resources=profiles,
            real_count=2,
            ai_count=4,
        )
        self.assertEqual(len(rows), 6, "六账号日更必须严格生成 6 条任务")

        for r in rows:
            raw = r.get("raw", {})
            lane = raw.get("path_lane")
            watermark = raw.get("source_watermark") or ""
            copywriting = r.get("copywriting", "")

            # 校验必须有角标或底账标记
            self.assertTrue(len(watermark) > 0, f"任务 {r.get('title')} 缺少画面角标/实勘底账水印")
            self.assertIn("【画面角标】", copywriting)

            if lane == "real":
                # 真实资产必须有实勘免责或验真声明
                ver_status = raw.get("verification_status", "")
                self.assertTrue("实勘" in ver_status or "验真" in ver_status)
            else:
                # AI 素材必须有权威机构或部委公文/标准
                evidence = raw.get("evidence_source", {})
                self.assertTrue(
                    evidence.get("authority_name") or raw.get("authority_name"),
                    f"AI 任务 {r.get('title')} 缺少权威机构出处"
                )

    def test_06_gdrive_sync_configuration_integrity(self):
        """【同步镜像】检验 Google Drive 镜像配置完整性与四大专属目录就绪状态"""
        cfg_file = ROOT_DIR / "data" / "gdrive_sync_config.json"
        self.assertTrue(cfg_file.exists(), "Google Drive 镜像配置文件必须已生成")

        with cfg_file.open("r", encoding="utf-8") as f:
            cfg = json.load(f)

        self.assertEqual(cfg.get("sync_mode"), "bi_directional_local_mirror")
        self.assertEqual(len(cfg.get("active_tabs", [])), 4)


if __name__ == "__main__":
    unittest.main()
