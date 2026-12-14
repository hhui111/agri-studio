#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_account_doctor_e2e.py - 创作者服务中心自动化账号体检与四级自愈端到端测试套件
================================================================================
验证重点：
1. 账号医生底账目录与 6 个标准矩阵账号（抖音 1~3 号、视频号 1~3 号）元数据完整性；
2. 自动化体检算法：信誉分拉取、站内信件解析、隐形限流 (Ghost Ban) 判定（近 3 条骤降超 80% 触发预警）；
3. 四级自愈体系全闭环：
   - L1 级：违规/减少推荐作品秒级私密化；
   - L2 级：AIGC 未声明作品自动补齐“内容由AI生成”合规声明；
   - L3 级：非原创误判智能穿透 AR 产业资源底账，起草带 RTK 航测、流转合同备案与部委标准的正式申诉书；
   - L4 级：流量受挫账号激活恢复期安全垫片模式，AM 自动阻断商业置顶，连续 4 天排产安全垫片；
4. 业务中枢深度联动：
   - VO（短视频运营助手）急诊室无缝融合账号医生症状与隐形限流预警；
   - VO 选题参谋在恢复期自动过滤商业硬广；
   - AM（短视频矩阵）发布前风控与首评置顶线程全面遵从恢复期风控拦截。
"""

import os
import sys
import json
import unittest
from pathlib import Path
from datetime import datetime

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import creator_paths
from creator_paths import (
    STANDARD_MATRIX_ACCOUNTS,
    CREATOR_DOCTOR_DIR,
    CREATOR_DOCTOR_DATA_DIR,
    CREATOR_DOCTOR_APPEALS_DIR,
    CREATOR_DOCTOR_REPORTS_DIR,
    CREATOR_DOCTOR_STATE_FILE,
)
import api_account_doctor
from scripts.account_doctor_runner import (
    AccountDoctor,
    build_l3_appeal_packet,
    get_account_meta,
)
import api_creator_assistant
import api_matrix_publish


class TestAccountDoctorE2E(unittest.TestCase):
    """账号医生与自愈修复端到端测试"""

    def setUp(self):
        creator_paths.ensure_creator_output_dirs()

    def test_01_doctor_paths_and_accounts(self):
        """验证医生目录结构与6大标准矩阵账号底账"""
        self.assertTrue(CREATOR_DOCTOR_DIR.exists(), "CREATOR_DOCTOR_DIR 必须存在")
        self.assertTrue(CREATOR_DOCTOR_DATA_DIR.exists(), "CREATOR_DOCTOR_DATA_DIR 必须存在")
        self.assertTrue(CREATOR_DOCTOR_APPEALS_DIR.exists(), "CREATOR_DOCTOR_APPEALS_DIR 必须存在")
        self.assertTrue(CREATOR_DOCTOR_REPORTS_DIR.exists(), "CREATOR_DOCTOR_REPORTS_DIR 必须存在")

        total_slots = sum(len(slots) for slots in STANDARD_MATRIX_ACCOUNTS.values())
        self.assertEqual(total_slots, 6, "必须严格覆盖6大标准矩阵账号")
        for plat in ["douyin", "wechat"]:
            for slot in ["1", "2", "3"]:
                self.assertIn(slot, STANDARD_MATRIX_ACCOUNTS[plat], f"账号 {plat}_{slot} 必须在矩阵底账中")
                acc = STANDARD_MATRIX_ACCOUNTS[plat][slot]
                self.assertTrue(acc.get("nickname"), f"{plat}_{slot} 必须包含昵称")
                self.assertTrue(acc.get("platform_id"), f"{plat}_{slot} 必须包含平台唯一标识")

    def test_02_account_diagnose_and_ghost_ban(self):
        """验证自动化体检与隐形限流(Ghost Ban)判定逻辑"""
        doctor = AccountDoctor(platform="douyin", slot="1")
        report = doctor._diagnose_from_local_data()

        self.assertEqual(report["platform"], "douyin")
        self.assertEqual(report["slot"], "1")
        self.assertIn("health_score", report)
        self.assertIn("traffic_baseline", report)

        # 测试正常流量基线
        normal_history = [
            {"play_count": 520}, {"play_count": 480}, {"play_count": 510},
            {"play_count": 490}, {"play_count": 530},
        ]
        base_normal = doctor.evaluate_traffic_baseline(normal_history)
        self.assertFalse(base_normal["ghost_ban_detected"], "正常播放不应触发 Ghost Ban")

        # 测试断崖式下跌 (>80% 跌幅)
        anomaly_history = [
            {"play_count": 50}, {"play_count": 30}, {"play_count": 40}, # 近期低迷
            {"play_count": 500}, {"play_count": 600}, {"play_count": 550}, # 历史正常
        ]
        base_anom = doctor.evaluate_traffic_baseline(anomaly_history)
        self.assertTrue(base_anom["ghost_ban_detected"], "剧降超80%必须判定为隐形限流")
        self.assertIn("骤降", base_anom["ghost_ban_reason"])

    def test_03_l1_and_l2_remediation(self):
        """验证 L1 秒级私密化 与 L2 AIGC 标识补齐自愈动作"""
        doctor = AccountDoctor(platform="douyin", slot="2")

        # 执行 L1 自愈
        res_l1 = doctor.run_healing(
            target_video_id="test_video_restricted_01",
            action="private",
            violation_type="commercial_sensitive"
        )
        self.assertTrue(res_l1.get("success"), "L1 私密化自愈必须执行成功")
        self.assertEqual(res_l1.get("level"), "L1")

        # 执行 L2 自愈
        res_l2 = doctor.run_healing(
            target_video_id="test_video_aigc_02",
            action="aigc_tag",
            violation_type="aigc_missing"
        )
        self.assertTrue(res_l2.get("success"), "L2 AIGC 打标补齐必须执行成功")
        self.assertEqual(res_l2.get("level"), "L2")

    def test_04_l3_appeal_packet_penetration(self):
        """验证 L3 智能申诉穿透 AR 底账提取无人机航测与合同物证"""
        meta = get_account_meta("wechat", "1")
        packet = build_l3_appeal_packet(
            platform="wechat",
            slot="1",
            account_meta=meta,
            target_video_id="test_video_fake_original",
            violation_type="non_original_misjudged",
        )

        self.assertTrue(packet.get("appeal_id"), "必须生成规范申诉流水号")
        self.assertIn("自然资发〔2023〕80号", packet.get("authoritative_citation", ""), "申诉必须引用部委权威规程")
        self.assertIn("GB/T 51183", packet.get("authoritative_citation", ""), "申诉必须引用高标准农田国家标准")

        # 验证 AR 资产物证
        evidence = packet.get("ar_evidence", {})
        self.assertTrue(evidence.get("rtk_drone_survey"), "必须关联大疆无人机航测实勘物证")
        self.assertTrue(evidence.get("contract_no"), "必须包含集体流转合同备案号")
        self.assertTrue(evidence.get("wechat_official_article"), "必须关联微信深度白皮书长文")

        # 验证申诉书物理文件落地
        appeal_file = Path(packet.get("appeal_doc_path", ""))
        self.assertTrue(appeal_file.exists(), f"申诉书必须物理落盘在 {appeal_file}")
        content = appeal_file.read_text(encoding="utf-8")
        self.assertIn("申诉陈述与事实澄清", content)
        self.assertIn("大疆经纬 M300 RTK", content)

    def test_05_l4_recovery_guard_and_am_blocking(self):
        """验证 L4 流量恢复期垫片模式激活与 AM 矩阵发布商业置顶拦截"""
        # 激活 douyin_1 为恢复期
        res_l4 = api_account_doctor.trigger_account_healing(
            platform="douyin",
            slot="1",
            action="buffer_mode",
            violation_type="traffic_suppressed",
        )
        self.assertTrue(res_l4.get("success"), "L4 恢复期激活必须成功")

        # 检查恢复期状态
        in_rec, rules = api_account_doctor.is_account_in_recovery("douyin", "1")
        self.assertTrue(in_rec, "douyin_1 必须处于恢复期有效状态")
        self.assertTrue(rules.get("pause_commercial_pins"), "恢复期必须要求暂停商业置顶")

        # 测试发布前风控拦截
        commercial_comment = "找地请加微信：180xxxx 官方土地流转居间服务，立即咨询！"
        filtered_comm, adj_kind, notices = api_account_doctor.apply_publish_recovery_guard(
            platform="douyin",
            slot="1",
            title="平原农田整治实录",
            top_comment=commercial_comment,
            content_kind="resource",
        )
        self.assertEqual(filtered_comm, "", "处于恢复期的商业置顶必须被强行剥离清空")
        self.assertTrue(any("剥离商业营销置顶评论" in n for n in notices), "必须输出剥离通知")

        # 测试正常账号不受拦截
        clean_comm, clean_kind, clean_notices = api_account_doctor.apply_publish_recovery_guard(
            platform="douyin",
            slot="3",
            title="正常视频",
            top_comment="欢迎讨论乡村产业发展",
            content_kind="resource",
        )
        self.assertEqual(clean_comm, "欢迎讨论乡村产业发展", "未受限账号评论正常保留")

    def test_06_vo_assistant_doctor_symptoms_integration(self):
        """验证 VO 短视频运营助手急诊室深度融合账号医生症状"""
        # 模拟调用 diagnose_recent3
        vo_res = api_creator_assistant.diagnose_recent3(platform="douyin", slot="1")
        self.assertTrue(vo_res.get("success"), "VO 诊断接口必须调用成功")

        # 检查是否成功注入 account_doctor
        doctor_card = vo_res.get("account_doctor")
        self.assertIsNotNone(doctor_card, "VO 诊断结果中必须包含 account_doctor 节点")
        self.assertIn("health_score", doctor_card)
        self.assertIn("doctor_actions", doctor_card)

        # 检查矩阵大盘接口
        summary = api_account_doctor.get_account_doctor_summary()
        self.assertIn("matrix_health_score", summary)
        self.assertEqual(len(summary.get("accounts", {})), 6, "大盘必须包含全矩阵6个账号")

    def test_07_recovery_mode_topic_filtering(self):
        """验证恢复期选题参谋只放行合规安全垫片"""
        raw_topics = [
            {"title": "成华区土地流转租金3000元超高投资回报", "content_kind": "resource"},
            {"title": "设施农业高标准大棚转让费明细咨询加微", "content_kind": "resource"},
            {"title": "2026年中央强农惠农政策实施方案权威解读", "content_kind": "knowledge"},
        ]
        filtered = api_account_doctor.filter_topics_for_recovery_mode("douyin", "1", raw_topics)
        self.assertEqual(len(filtered), 1, "商业硬广选题必须被严格过滤")
        self.assertEqual(filtered[0]["title"], "2026年中央强农惠农政策实施方案权威解读")


if __name__ == "__main__":
    unittest.main()
