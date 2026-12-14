#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信客户端沟通页签 P0 回归测试（2026-08-03 全面审计修复）

锁定的关键行为：
1. 发送开关：默认草稿模式，不给 patrol 脚本传 --send；显式 allow_send 才真发。
2. 跨页签隔离：桌面微信自动化不再覆写视频号页签的 wechat_reply_settings.json。
3. 合规状态机：声称 approved 但无审批人署名 → 降级 pending_review 且关闭 autopilot。
4. 授权来源白名单：manual_input 这类不可追溯来源必须被拒。
5. 进程兜底：Web 重启后（processes 为空）仍能按进程名识别与清理桌面自动化。
6. 物理桌面互斥：有其它自动化占用鼠标时拒绝启动。
7. 日志隔离：wechat_desktop scope 不返回视频号调度器日志。
8. 导出目录与「本地线索夹」按钮一致。
"""
import unittest
from pathlib import Path
from unittest import mock

import api_social


class WechatSendGuardTests(unittest.TestCase):
    """发送开关闭环：默认不发，显式开启才发。"""

    def _run_start(self, platform, **kwargs):
        """跑一遍 start_social，捕获 Popen 的 args 与 env，不真的起进程。"""
        captured = {}

        class FakeProc:
            pid = 424242

            def poll(self):
                return None

        def fake_popen(args, **pk):
            captured["args"] = args
            captured["env"] = pk.get("env", {})
            return FakeProc()

        api_social.processes[platform] = None
        with mock.patch.object(api_social.subprocess, "Popen", side_effect=fake_popen), \
             mock.patch.object(api_social, "find_processes_containing", return_value=[]), \
             mock.patch.object(api_social, "is_any_reply_or_exposure_running", return_value=(False, "")), \
             mock.patch.object(Path, "exists", return_value=True), \
             mock.patch.object(Path, "mkdir", return_value=None), \
             mock.patch("builtins.open", mock.mock_open()):
            res = api_social.start_social(platform, **kwargs)
        api_social.processes[platform] = None
        return res, captured

    def test_patrol_defaults_to_draft_mode(self):
        """不传 allow_send 时，绝不能给巡逻脚本带 --send。"""
        res, cap = self._run_start("wechat_patrol")
        self.assertTrue(res["success"], res)
        self.assertNotIn("--send", cap["args"],
                         "默认必须是草稿模式，不能硬编码 --send 直接给农户发消息")
        self.assertEqual(cap["env"].get("WECHAT_EMBODIED_ALLOW_SEND"), "0")
        self.assertEqual(cap["env"].get("WECHAT_SEND_MODE_EXPLICIT"), "1")

    def test_patrol_real_send_requires_explicit_flag(self):
        """显式 allow_send=True 才允许真实发送。"""
        res, cap = self._run_start("wechat_patrol", allow_send=True)
        self.assertTrue(res["success"], res)
        self.assertIn("--send", cap["args"])
        self.assertEqual(cap["env"].get("WECHAT_EMBODIED_ALLOW_SEND"), "1")

    def test_embodied_respects_allow_send(self):
        """队列批量模式同样受开关控制，不再恒为草稿空转。"""
        _, cap_off = self._run_start("wechat_embodied")
        self.assertEqual(cap_off["env"].get("WECHAT_EMBODIED_ALLOW_SEND"), "0")

        _, cap_on = self._run_start("wechat_embodied", allow_send=True)
        self.assertEqual(cap_on["env"].get("WECHAT_EMBODIED_ALLOW_SEND"), "1")

    def test_dry_run_disabled_so_robot_can_actually_click(self):
        """DRY_RUN 是物理动作总闸（platform_driver_v1.MacOSDriver），缺省 "1" 会拦截一切点击。

        它与 ALLOW_SEND 是两个不同层次：
          DRY_RUN=0  → 允许移动鼠标/点击/打字，机器人才能操作界面
          ALLOW_SEND → 只决定最后那一下「发送」是否执行
        所以草稿模式也必须 DRY_RUN=0，否则机器人连界面都点不动，整个流程空转。
        """
        _, cap_draft = self._run_start("wechat_patrol")
        self.assertEqual(cap_draft["env"].get("WECHAT_EMBODIED_DRY_RUN"), "0",
                         "草稿模式仍需允许物理点击，只是最后不发送")
        self.assertEqual(cap_draft["env"].get("WECHAT_EMBODIED_ALLOW_SEND"), "0")

        _, cap_send = self._run_start("wechat_patrol", allow_send=True)
        self.assertEqual(cap_send["env"].get("WECHAT_EMBODIED_DRY_RUN"), "0")
        self.assertEqual(cap_send["env"].get("WECHAT_EMBODIED_ALLOW_SEND"), "1")

    def test_desktop_mode_does_not_overwrite_channels_settings(self):
        """桌面微信启动不得改写视频号页签的 wechat_reply_settings.json。"""
        written = []
        real_write = Path.write_text

        def spy_write_text(self, *a, **k):
            written.append(str(self))
            return real_write(self, *a, **k)

        class FakeProc:
            pid = 1
            def poll(self):
                return None

        api_social.processes["wechat_patrol"] = None
        with mock.patch.object(api_social.subprocess, "Popen", return_value=FakeProc()), \
             mock.patch.object(api_social, "find_processes_containing", return_value=[]), \
             mock.patch.object(api_social, "is_any_reply_or_exposure_running", return_value=(False, "")), \
             mock.patch.object(Path, "exists", return_value=True), \
             mock.patch.object(Path, "mkdir", return_value=None), \
             mock.patch.object(Path, "write_text", spy_write_text), \
             mock.patch("builtins.open", mock.mock_open()):
            api_social.start_social("wechat_patrol")
        api_social.processes["wechat_patrol"] = None

        self.assertFalse(
            [p for p in written if "wechat_reply_settings.json" in p],
            "桌面微信自动化不应写视频号页签的配置文件（会造成跨页签发送权限劫持）",
        )


class WechatMissionComplianceTests(unittest.TestCase):
    """合规状态机：审批留痕 + 授权来源可追溯。"""

    def test_approved_without_approver_downgrades(self):
        """声称 approved 但没有审批人 → 降级 pending_review，并关掉 autopilot。"""
        item = api_social._normalize_wechat_mission({
            "target": "王大爷",
            "goal": "日常服务随访",
            "consent_source": "inbound_inquiry",
            "approval_status": "approved",
            "autopilot_enabled": True,
        })
        self.assertEqual(item["approval_status"], "pending_review")
        self.assertFalse(item["autopilot_enabled"],
                         "未经署名审批的任务不得无人值守执行")

    def test_approved_with_approver_kept(self):
        item = api_social._normalize_wechat_mission({
            "target": "王大爷",
            "goal": "日常服务随访",
            "consent_source": "inbound_inquiry",
            "approval_status": "approved",
            "approved_by": "辉哥",
            "autopilot_enabled": True,
        })
        self.assertEqual(item["approval_status"], "approved")
        self.assertTrue(item["autopilot_enabled"])

    def test_falsy_approver_values_still_downgrade(self):
        """None/0/False/空格 都不算有效审批人署名。

        回归防护：str(None) == "None" 是非空字符串，
        若用 dict 默认值而非 `or ""`，这些值会被当成有效署名从而绕过降级闸。
        """
        for bogus in (None, 0, False, "", "   ", "\t\n"):
            item = api_social._normalize_wechat_mission({
                "target": "王大爷",
                "goal": "随访",
                "consent_source": "inbound_inquiry",
                "approval_status": "approved",
                "approved_by": bogus,
                "autopilot_enabled": True,
            })
            self.assertEqual(
                item["approval_status"], "pending_review",
                f"approved_by={bogus!r} 不是有效署名，必须降级为 pending_review",
            )
            self.assertFalse(
                item["autopilot_enabled"],
                f"approved_by={bogus!r} 时绝不能保留无人值守权限",
            )

    def test_none_consent_source_rejected(self):
        """consent_source=None 不能变成字符串 "None" 混过白名单。"""
        item = api_social._normalize_wechat_mission({
            "target": "王大爷",
            "goal": "随访",
            "consent_source": None,
            "approval_status": "approved",
            "approved_by": "辉哥",
        })
        self.assertEqual(item["consent_source"], "")
        errors = api_social._validate_wechat_mission(item, 0)
        self.assertTrue(any("consent_source" in e for e in errors))

    def test_untraceable_consent_source_rejected(self):
        """manual_input 这类「点一下就算同意」的来源必须被拒。"""
        item = api_social._normalize_wechat_mission({
            "target": "王大爷",
            "goal": "日常服务随访",
            "consent_source": "manual_input",
            "approval_status": "approved",
            "approved_by": "辉哥",
        })
        errors = api_social._validate_wechat_mission(item, 0)
        self.assertTrue(any("consent_source" in e for e in errors),
                        f"不可追溯的授权来源应被拒绝，实际 errors={errors}")

    def test_do_not_contact_blocks_approval(self):
        item = api_social._normalize_wechat_mission({
            "target": "王大爷",
            "goal": "随访",
            "consent_source": "inbound_inquiry",
            "approval_status": "approved",
            "approved_by": "辉哥",
            "do_not_contact": True,
        })
        errors = api_social._validate_wechat_mission(item, 0)
        self.assertTrue(any("do_not_contact" in e for e in errors))

    def test_save_returns_field_level_errors(self):
        """保存失败要能回显具体哪条哪个字段，而不是笼统一句话。"""
        res = api_social.save_wechat_mission_queue([
            {"target": "", "goal": "", "consent_source": ""},
        ])
        self.assertFalse(res["success"])
        self.assertTrue(res["errors"])
        self.assertTrue(any("第 1 条" in e for e in res["errors"]))

    def test_save_rejects_non_list(self):
        res = api_social.save_wechat_mission_queue("not-a-list")
        self.assertFalse(res["success"])


class WechatProcessFallbackTests(unittest.TestCase):
    """Web 服务重启后 processes 字典为空，必须靠进程名兜底。"""

    def test_process_name_map_covers_both_modes(self):
        self.assertEqual(
            set(api_social.DESKTOP_WECHAT_PROCESS_NAMES),
            {"wechat_patrol", "wechat_embodied"},
        )

    def test_status_detects_running_after_restart(self):
        """内存无记录但进程在跑 → 状态必须是 running，防止重复拉起抢鼠标。"""
        api_social.processes["wechat_patrol"] = None

        def fake_find(*needles):
            return [999] if "patrol_reply_service.py" in needles else []

        with mock.patch.object(api_social, "find_processes_containing", side_effect=fake_find), \
             mock.patch.object(Path, "exists", return_value=False), \
             mock.patch.object(api_social, "get_scheduler_detail", return_value={}):
            status = api_social.get_social_status()

        self.assertEqual(status.get("wechat_patrol"), "running",
                         "重启后失忆会让 UI 解锁启动按钮，导致多实例互抢鼠标")

    def test_start_refuses_when_already_running_by_name(self):
        api_social.processes["wechat_patrol"] = None
        with mock.patch.object(api_social, "find_processes_containing", return_value=[777]), \
             mock.patch.object(Path, "exists", return_value=True):
            res = api_social.start_social("wechat_patrol")
        self.assertTrue(res["success"])
        self.assertIn("已在运行中", res["message"])

    def test_stop_kills_orphan_by_process_name(self):
        """停止时必须按进程名兜底强杀，否则孤儿进程会继续发消息。"""
        api_social.processes["wechat_patrol"] = None
        killed = {}

        def fake_kill(*needles):
            killed["needles"] = needles
            return [1234]

        with mock.patch.object(api_social, "kill_matching_processes", side_effect=fake_kill), \
             mock.patch.object(api_social.subprocess, "run",
                               return_value=mock.Mock(stdout="")), \
             mock.patch.object(Path, "exists", return_value=False), \
             mock.patch.object(api_social, "time", mock.Mock(sleep=lambda *_: None)):
            res = api_social.stop_social("wechat_patrol")

        self.assertTrue(res["success"])
        self.assertIn("patrol_reply_service.py", killed.get("needles", ()))

    def test_start_blocked_by_physical_conflict(self):
        """其它自动化正占用桌面时，必须拒绝启动而不是并发抢鼠标。"""
        api_social.processes["wechat_patrol"] = None
        with mock.patch.object(api_social, "find_processes_containing", return_value=[]), \
             mock.patch.object(api_social, "is_any_reply_or_exposure_running",
                               return_value=(True, "douyin_exposure (douyin_scheduler.py)")), \
             mock.patch.object(Path, "exists", return_value=True):
            res = api_social.start_social("wechat_patrol")

        self.assertFalse(res["success"])
        self.assertIn("物理冲突", res["error"])


class WechatLogRoutingTests(unittest.TestCase):
    """日志必须来自本页签的业务，不能串到视频号调度器。"""

    def test_desktop_scope_does_not_return_channels_scheduler_log(self):
        sentinel = "我是视频号回复调度器的日志，不该出现在桌面微信控制台"

        def fake_tail(path, *a, **k):
            if str(path) == str(api_social.WECHAT_SCHEDULER_LOG):
                return sentinel
            return "[INFO] patrol running"

        with mock.patch.object(api_social, "tail_text_file", side_effect=fake_tail), \
             mock.patch.object(api_social, "find_processes_containing", return_value=[]), \
             mock.patch.object(Path, "exists", return_value=True):
            logs = api_social.get_social_logs(scope="wechat_desktop")

        self.assertNotIn(sentinel, logs)

    def test_desktop_scope_handles_missing_logs(self):
        with mock.patch.object(Path, "exists", return_value=False):
            logs = api_social.get_social_logs(scope="wechat_desktop")
        self.assertIn("等待任务启动", logs)


class WechatExportPathTests(unittest.TestCase):
    """导出目录必须和「本地线索夹」按钮打开的目录一致。"""

    def test_export_lands_in_leads_dir(self):
        try:
            import openpyxl  # noqa: F401
        except Exception:
            self.skipTest("openpyxl 未安装（沙箱环境），跳过导出落盘路径校验")

        leads = [{
            "time": "2026-08-03", "platform": "微信", "account": "-",
            "source_type": "微信私域", "status": "⏳ 待补全", "nickname": "王大爷",
            "phone": "13800001111", "wechat": "-", "id_card": "-",
            "intent": "想流转20亩", "wechat_added": False,
        }]
        saved = {}

        class FakeWS:
            title = ""
            max_row = 2
            def append(self, row): pass
            def cell(self, **kw): return mock.Mock()

        class FakeWB:
            def __init__(self):
                self.active = FakeWS()
            def save(self, p): saved["path"] = p

        with mock.patch.object(api_social, "get_unified_leads", return_value=leads), \
             mock.patch("openpyxl.Workbook", FakeWB), \
             mock.patch.object(Path, "mkdir", return_value=None):
            res = api_social.export_unified_leads(platform_filter="wechat")

        self.assertTrue(res["success"], res)
        self.assertIn("/leads/", saved["path"].replace("\\", "/"),
                      "导出应落在 ~/leads，与线索夹按钮一致，否则用户找不到文件")
        self.assertNotIn("/Downloads/", saved["path"].replace("\\", "/"))

    def test_export_path_source_uses_leads_dir(self):
        """源码级兜底校验：不依赖 openpyxl 也能锁住导出目录。"""
        src = (Path(__file__).resolve().parent.parent / "api_social.py").read_text(encoding="utf-8")
        self.assertNotIn('Path.home() / f"Downloads/{file_prefix}商机导出', src)
        self.assertIn('export_dir = Path.home() / "leads"', src)


class WechatFrontendContractTests(unittest.TestCase):
    """前端契约：不得再出现硬编码过审与明文号码。"""

    def setUp(self):
        root = Path(__file__).resolve().parent.parent
        self.js = (root / "web/static/js/tabs/wechat.js").read_text(encoding="utf-8")
        self.html = (root / "web/tabs/wechat.html").read_text(encoding="utf-8")

    def test_no_hardcoded_manual_input_consent(self):
        self.assertNotIn('consent_source: "manual_input"', self.js)

    def test_no_hardcoded_approved_status(self):
        self.assertNotIn('approval_status: "approved"', self.js,
                         "审批状态应由是否填写审批人决定，不能硬编码")

    def test_send_toggle_present_and_passed(self):
        self.assertIn("chkWechatAllowSend", self.html)
        self.assertIn("allow_send", self.js)

    def test_uses_desktop_log_scope(self):
        self.assertIn("wechat_desktop", self.js)
        self.assertNotIn("scope: 'wechat' }", self.js)

    def test_masking_helpers_used(self):
        self.assertIn("maskPhoneValue", self.js)
        self.assertIn("maskIdCardValue", self.js)
        self.assertIn("renderMaskedCell", self.js)

    def test_teardown_hook_exported(self):
        self.assertIn("destroyWechatTab", self.js)

    def test_queue_render_escapes_user_input(self):
        """队列卡片里的 target/goal 来自用户输入或磁盘文件，必须转义。"""
        self.assertNotIn("${item.target}", self.js)
        self.assertNotIn("${item.goal}", self.js)
        self.assertIn("escapeHtml(item.target)", self.js)

    def test_export_button_label_matches_xlsx(self):
        self.assertNotIn("导出为 CSV", self.html,
                         "后端用 openpyxl 导出 xlsx，按钮文案不应写 CSV")


class CoreTeardownTests(unittest.TestCase):
    def test_core_switch_subtab_calls_teardown(self):
        root = Path(__file__).resolve().parent.parent
        core = (root / "web/static/js/core.js").read_text(encoding="utf-8")
        self.assertIn("teardownSubTab", core)
        self.assertIn("_activeSubTabId", core)


class GrowthShadowRouteTests(unittest.TestCase):
    """域路由不能成为绕过合规校验的第二条通路。"""

    def test_engager_delegates_to_api_social(self):
        root = Path(__file__).resolve().parent.parent
        src = (root / "growth/engager.py").read_text(encoding="utf-8")
        self.assertNotIn('DATA_DIR / "wechat_mission_queue.json"', src,
                         "影子队列文件会绕过合规闸且与执行端读的不是同一份")
        self.assertIn("api_social", src)

    def test_growth_aliases_in_write_gate(self):
        try:
            import agri_studio
        except Exception as e:
            # 沙箱缺 flask 等依赖时退化为源码级校验，保证约束仍被锁住
            src = (Path(__file__).resolve().parent.parent / "agri_studio.py").read_text(encoding="utf-8")
            for alias in ("growth.save_wechat_missions", "save_wechat_missions"):
                self.assertIn(alias, src, f"{alias} 必须出现在写闸白名单中（{e}）")
            return
        for alias in ("growth.save_wechat_missions", "save_wechat_missions"):
            self.assertIn(alias, agri_studio.PROTECTED_WRITE_ACTIONS,
                          f"{alias} 会写队列并驱动真实发消息，必须走写闸")


if __name__ == "__main__":
    unittest.main(verbosity=2)
