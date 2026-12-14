#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
8899工作台矩阵账号登录态实时巡检与自动拉起哨兵 (Account Health Watchdog)
功能：
1. 实时检验视频号与抖音各矩阵账号的登录凭证与会话状态
2. 一旦检测到失效，自动联动状态台账并广播
3. 在活跃时间段（07:30 - 23:30）自动在 Mac 桌面调起 Chrome 扫码窗口（带防抖动保护）
4. 同步通过飞书机器人推送高优告警卡片，通知扫码
5. 扫码成功后自动关闭窗口并热重载凭证，实现全自动自愈
"""
import datetime
import fcntl
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time

BASE_DIR = Path("/path/to/home/csMVP").resolve()
STUDIO_DIR = BASE_DIR / "agri_studio"
WECHAT_DIR = BASE_DIR / "wechat_channels"
STATE_FILE = STUDIO_DIR / "account_health_state.json"

# 每日固定登录策略：同一登录日内同一账号最多飞书提醒 1 次；23:00–次日固定扫码时间免打扰
FEISHU_QUIET_START = 23
FEISHU_QUIET_END = 7

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] [AccountHealthGuard] %(message)s")


def _get_wechat_schedule():
    """读取视频号 daily_login 的固定扫码时间、登录日与守护进程存活状态。"""
    scan_t = datetime.time(7, 0)
    now_dt = datetime.datetime.now()
    login_day = now_dt.date().isoformat()
    daemon_running = False
    try:
        wc_str = str(WECHAT_DIR)
        if wc_str not in sys.path:
            sys.path.insert(0, wc_str)
        import daily_login as _dl
        scan_t = _dl.scan_time()
        login_day = _dl.today()
        lock_path = _dl.ROOT / "service.lock"
        if lock_path.exists():
            with open(lock_path, "a") as lf:
                try:
                    fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(lf, fcntl.LOCK_UN)
                    daemon_running = False
                except BlockingIOError:
                    daemon_running = True
    except Exception as e:
        logging.warning(f"读取 daily_login 配置失败，使用默认 07:00: {e}")
        if now_dt.time() < scan_t:
            login_day = (now_dt.date() - datetime.timedelta(days=1)).isoformat()
    return scan_t, login_day, daemon_running


def _read_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "last_check_ts": 0,
        "last_popup_ts": {},
        "last_feishu_ts": {},
        "expired_accounts": [],
    }


def _save_state(state):
    try:
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        logging.warning(f"保存账号健康状态文件失败: {e}")


def check_accounts_health():
    """执行账号健康状态评估"""
    try:
        import api_matrix_publish
        res = api_matrix_publish.check_accounts_login_status()
        return res
    except Exception as e:
        logging.error(f"检查账号登录态异常: {e}")
        return {"success": False, "error": str(e), "all_ready": False, "accounts": {}}


def launch_login_window(platform: str, slot: str, account_id: str = ""):
    """唤起对应账号的桌面登录扫码窗口"""
    try:
        import api_matrix_publish
        res = api_matrix_publish.launch_account_browser_login(platform=platform, slot=slot, account_id=account_id)
        logging.info(f"🚀 已触发唤起登录窗口 [{platform} slot={slot}]: {res.get('message') or res.get('error')}")
        return res
    except Exception as e:
        logging.error(f"唤起登录窗口失败 [{platform} slot={slot}]: {e}")
        return {"success": False, "error": str(e)}


def notify_feishu(expired_accounts: list):
    """通过飞书向主通道推送告警卡片"""
    try:
        from feishu_dispatcher import dispatch_feishu_message
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        lines = []
        for a in expired_accounts:
            lines.append(f"• **{a.get('name', '未知账号')}** ({a.get('platform', '')} 槽位 {a.get('slot', '1')})：{a.get('detail', '凭证已过期')}")
        
        account_list_text = "\n".join(lines)
        card_content = (
            f"⚠️ **【8899 工作台】检测到矩阵账号登录态失效！**\n\n"
            f"**失效账号清单：**\n{account_list_text}\n\n"
            f"🕒 **检测时间：** {now_str}\n"
            f"💡 **自愈状态：** 系统已在 Mac 桌面自动拉起独立扫码窗口，请使用对应手机微信/抖音扫码确认；"
            f"或前往 8899 工作台顶部点击【🔴 一键调起】扫码恢复。"
        )
        res = dispatch_feishu_message(
            bot_id="xiaoyu",
            content=card_content,
            title="🚨 8899 矩阵账号登录态失效告警",
            msg_type="card"
        )
        logging.info(f"📨 飞书告警已发送: {res.get('success')}")
        return res
    except Exception as e:
        logging.warning(f"飞书告警推送异常: {e}")
        return {"success": False, "error": str(e)}


def check_and_heal(auto_popup: bool = True, auto_notify_feishu: bool = True):
    """
    核心巡检自愈逻辑（遵循每日固定时间登录、登录后当天不再打扰原则）：
    1. 读取 daily_login 固定扫码时间（config.json 的 time，默认 07:00）与登录日
    2. 视频号仅在达到固定扫码时间后、且尚未完成当日登录时触发，弹窗由 daily_login --daemon 统一接管防并发打架
    3. 同一登录日内，飞书登录提醒每个账号最多推送 1 次；当日登录完成后不再触发任何提示或弹窗
    """
    state = _read_state()
    now_ts = time.time()
    now_dt = datetime.datetime.now()
    now_hour = now_dt.hour
    now_time = now_dt.time()
    scan_t, login_day, wechat_daemon_running = _get_wechat_schedule()

    wechat_due = (now_time >= scan_t) and (now_hour < FEISHU_QUIET_START)
    douyin_active = (FEISHU_QUIET_END <= now_hour < FEISHU_QUIET_START)

    # 跨入新登录日时，重置当日已通知清单
    if state.get("feishu_notified_day") != login_day:
        state["feishu_notified_day"] = login_day
        state["feishu_notified_ids_today"] = []

    health = check_accounts_health()
    if not health.get("success"):
        return health

    all_ready = health.get("all_ready", False)
    accounts = health.get("accounts", {})
    expired_accounts = [acc for acc in accounts.values() if not acc.get("is_logged_in")]

    state["last_check_ts"] = now_ts
    state["expired_accounts"] = [a.get("id") for a in expired_accounts]

    last_popup_map = state.get("last_popup_ts", {})
    last_feishu_map = state.get("last_feishu_ts", {})

    # 若全部正常，保留 feishu_notified_ids_today（绝不清空），防止短暂抖动导致同一天重复推送飞书
    if all_ready or not expired_accounts:
        _save_state(state)
        return health

    # 仅处理当前已到固定提醒/弹窗窗口的失效账号
    due_expired = []
    for acc in expired_accounts:
        plat = acc.get("platform", "wechat")
        if plat == "wechat":
            if wechat_due:
                due_expired.append(acc)
        else:
            if douyin_active:
                due_expired.append(acc)

    if not due_expired:
        _save_state(state)
        return health

    logging.warning(f"⚠️ 发现 {len(due_expired)} 个账号待登录: {[a.get('name') for a in due_expired]}")

    # 1. 自动弹窗扫码：
    #    - 视频号由 daily_login.py --daemon 统一按固定时间单窗口拉起，若守护进程活着则不重复拉起，避免双进程打架；
    #    - 抖音由哨兵按 15 分钟防抖拉起（且仅在活跃时段）。
    if auto_popup:
        for acc in due_expired:
            plat = acc.get("platform", "wechat")
            if plat == "wechat" and wechat_daemon_running:
                continue
            aid = str(acc.get("id") or "")
            last_pop = last_popup_map.get(aid, 0)
            if now_ts - last_pop > 900:
                slot = str(acc.get("slot", "1"))
                launch_res = launch_login_window(platform=plat, slot=slot, account_id=aid)
                if launch_res.get("success"):
                    last_popup_map[aid] = now_ts

    # 2. 飞书卡片推送：同一登录日内每个失效账号最多提醒 1 次（汇总为一张卡），绝不盘中刷屏
    if auto_notify_feishu:
        notified_today = set(state.get("feishu_notified_ids_today") or [])
        unnotified = [a for a in due_expired if str(a.get("id") or "") not in notified_today]
        if unnotified:
            res = notify_feishu(unnotified)
            if res.get("success"):
                state["last_feishu_combined_ts"] = now_ts
                for a in unnotified:
                    aid = str(a.get("id") or "")
                    if aid:
                        notified_today.add(aid)
                        last_feishu_map[aid] = now_ts
                state["feishu_notified_ids_today"] = sorted(notified_today)
                state["feishu_notified_ids"] = sorted(notified_today)

    state["last_popup_ts"] = last_popup_map
    state["last_feishu_ts"] = last_feishu_map
    _save_state(state)

    return health


if __name__ == "__main__":
    print("==================================================")
    print("🔍 运行矩阵账号登录态实时巡检与自愈哨兵...")
    print("==================================================")
    res = check_and_heal(auto_popup=True, auto_notify_feishu=True)
    print(f"检测结果: all_ready={res.get('all_ready')}, total={res.get('total')}, ready={res.get('ready_count')}")
    for k, v in res.get("accounts", {}).items():
        print(f" • {v.get('name')} ({v.get('platform')}) -> {v.get('badge')} [{v.get('status_text')}]")
    print("==================================================")
