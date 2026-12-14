#!/usr/bin/env python3
"""
单元测试：平台定时发布安全窗口与错峰算法 (resolve_safe_publish_time)
1. 验证 130 分钟安全阈值（平台硬门槛 120 分钟 + 10 分钟缓冲）
2. 验证晨间/午间/晚间不同时段的智能匹配与跨天顺延
3. 验证矩阵不同 slot 账号的错峰分发机制（杜绝撞车）
4. 验证用户显式指定时间但窗口不足时的自愈顺延
"""
import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import api_daily_ops


class TestSafePublishTime(unittest.TestCase):

    def test_morning_picks_today_first_slot(self):
        """早晨 08:00 判定：安全窗口 10:10，账号 1 成功匹配今日 11:30 黄金档"""
        now = datetime(2026, 10, 14, 8, 0, 0)
        res = api_daily_ops.resolve_safe_publish_time(account_key="douyin_1", base_time=now)
        self.assertEqual(res, "2026-10-14 11:30:00")

    def test_midday_skips_expired_slot_picks_evening(self):
        """中午 10:30 判定：安全窗口 12:40，今日 11:30 已不可选，顺延至今日 19:30"""
        now = datetime(2026, 10, 14, 10, 30, 0)
        res = api_daily_ops.resolve_safe_publish_time(account_key="douyin_1", base_time=now)
        self.assertEqual(res, "2026-10-14 19:30:00")

    def test_night_rolls_over_to_tomorrow(self):
        """晚间 18:30 判定：安全窗口 20:40，今日 11:30 与 19:30 均已失效，跨天顺延至次日 11:30"""
        now = datetime(2026, 10, 14, 18, 30, 0)
        res = api_daily_ops.resolve_safe_publish_time(account_key="douyin_1", base_time=now)
        self.assertEqual(res, "2026-10-15 11:30:00")

    def test_matrix_slots_staggered(self):
        """矩阵账号错峰验证：slot 1(11:30), slot 2(12:10), slot 3(15:30)，两两错峰间隔 >= 20分钟"""
        now = datetime(2026, 10, 14, 8, 0, 0)
        t1 = api_daily_ops.resolve_safe_publish_time(account_key="douyin_1", base_time=now)
        t2 = api_daily_ops.resolve_safe_publish_time(account_key="douyin_2", base_time=now)
        t3 = api_daily_ops.resolve_safe_publish_time(account_key="douyin_3", base_time=now)

        dt1 = datetime.strptime(t1, "%Y-%m-%d %H:%M:%S")
        dt2 = datetime.strptime(t2, "%Y-%m-%d %H:%M:%S")
        dt3 = datetime.strptime(t3, "%Y-%m-%d %H:%M:%S")

        self.assertEqual(t1, "2026-10-14 11:30:00")
        self.assertEqual(t2, "2026-10-14 12:10:00")
        self.assertEqual(t3, "2026-10-14 15:30:00")

        # 验证错峰时差
        self.assertGreaterEqual((dt2 - dt1).total_seconds(), 20 * 60)
        self.assertGreaterEqual((dt3 - dt2).total_seconds(), 20 * 60)

    def test_wechat_channels_slots(self):
        """微信视频号账号错峰验证"""
        now = datetime(2026, 10, 14, 8, 0, 0)
        t1 = api_daily_ops.resolve_safe_publish_time(account_key="wechat_1", base_time=now)
        t2 = api_daily_ops.resolve_safe_publish_time(account_key="wechat_2", base_time=now)
        self.assertEqual(t1, "2026-10-14 11:30:00")
        self.assertEqual(t2, "2026-10-14 12:10:00")

    def test_custom_target_valid_preserved(self):
        """用户指定合法时间（>= 130 分钟），应直接保留该时间"""
        now = datetime(2026, 10, 14, 8, 0, 0)
        target = "2026-10-14 16:45:00"
        res = api_daily_ops.resolve_safe_publish_time(account_key="douyin_1", desired_time=target, base_time=now)
        self.assertEqual(res, "2026-10-14 16:45:00")

    def test_custom_target_too_soon_pushed_forward(self):
        """用户指定时间不足 130 分钟（如只剩 30 分钟），自动落入后续可用黄金时段"""
        now = datetime(2026, 10, 14, 8, 0, 0)
        # 8:30 只隔 30 分钟，不满足 130 分钟
        target = "2026-10-14 08:30:00"
        res = api_daily_ops.resolve_safe_publish_time(account_key="douyin_1", desired_time=target, base_time=now)
        dt = datetime.strptime(res, "%Y-%m-%d %H:%M:%S")
        # 应该自动对齐到今日后续可用黄金时段 11:30:00
        self.assertGreaterEqual(dt, datetime(2026, 10, 14, 10, 10, 0))
        self.assertEqual(res, "2026-10-14 11:30:00")

    def test_expired_desired_time_auto_postponed(self):
        """测试排期时间已过（如已是19:00，排期仍为15:30）：应自动顺延至次日黄金档"""
        now = datetime(2026, 10, 16, 19, 0, 0)
        target = "2026-10-16 15:30:00"
        res = api_daily_ops.resolve_safe_publish_time(account_key="douyin_3", desired_time=target, base_time=now)
        dt = datetime.strptime(res, "%Y-%m-%d %H:%M:%S")
        self.assertGreaterEqual(dt, datetime(2026, 10, 16, 21, 10, 0))
        self.assertEqual(res, "2026-10-17 15:30:00")


if __name__ == "__main__":
    unittest.main()

