#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
出海社媒账号会话管理与一键桌面唤起登录模块 (Foreign Trade Social Auth Manager)
支持平台：Facebook, LinkedIn, X, TikTok, WhatsApp Web

核心能力：
1. 会话健康度实时检测：结合 ~/.dsh/auth/ 凭证与 08_自动化/social_patrol 巡检报告
2. 一键唤起桌面真机浏览器：通过新加坡住宅代理 (127.0.0.1:7897) 唤起专属持久化 Chrome 会话
3. 登录态自动拦截与同步：辉哥在桌面浏览器完成登录/验证后，自动导出 storageState 覆写保险库并解除告警
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

HOME = Path.home()
AUTH_DIR = HOME / ".dsh" / "auth"
PATROL_REPORT_FILE = HOME / "Documents" / "外贸经营管理（Lao W）" / "08_自动化" / "social_patrol" / "reports" / "latest.json"
SOCIAL_OPS_FILE = HOME / ".openclaw" / "workspace" / "foreign_trade" / "social_ops.json"
PROFILE_BASE = HOME / "Documents" / "外贸经营管理（Lao W）" / "08_自动化" / "profiles"

PROXY_SERVER = "http://127.0.0.1:7897"
UA_REAL = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)

PLATFORM_CONFIGS = {
    "facebook": {
        "name": "Facebook",
        "display_name": "Facebook (Hui Wang)",
        "auth_file": "social_facebook_storage.json",
        "login_url": "https://www.facebook.com/",
        "key_cookie": "c_user",
        "check_domain": ".facebook.com",
    },
    "linkedin": {
        "name": "LinkedIn",
        "display_name": "LinkedIn (王辉 / UQD)",
        "auth_file": "social_linkedin_storage.json",
        "login_url": "https://www.linkedin.com/feed/",
        "key_cookie": "li_at",
        "check_domain": ".linkedin.com",
    },
    "x": {
        "name": "X",
        "display_name": "X (@YulinghuiUQD)",
        "auth_file": "social_x_storage.json",
        "login_url": "https://x.com/home",
        "key_cookie": "auth_token",
        "check_domain": ".x.com",
    },
    "tiktok": {
        "name": "TikTok",
        "display_name": "TikTok (@yulinghui_official)",
        "auth_file": "social_tiktok_storage.json",
        "login_url": "https://www.tiktok.com/",
        "key_cookie": "sessionid",
        "check_domain": ".tiktok.com",
    },
    "whatsapp": {
        "name": "WhatsApp",
        "display_name": "WhatsApp Web",
        "auth_file": "social_whatsapp_storage.json",
        "login_url": "https://web.whatsapp.com/",
        "key_cookie": "wa_web_access_token",
        "check_domain": "web.whatsapp.com",
    },
}

_ACTIVE_LOGIN_THREADS = {}
_LOGIN_LOCK = threading.Lock()


def get_social_accounts_status() -> dict:
    """获取出海社媒五平台的实时登录健康度"""
    patrol_data = {}
    if PATROL_REPORT_FILE.is_file():
        try:
            patrol_data = json.loads(PATROL_REPORT_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    patrol_platforms = patrol_data.get("platforms", {})
    accounts = {}
    all_ready = True
    total_valid = 0

    for pid, cfg in PLATFORM_CONFIGS.items():
        auth_file = AUTH_DIR / cfg["auth_file"]
        has_auth_file = auth_file.is_file()
        cookies_count = 0
        has_key_cookie = False

        if has_auth_file:
            try:
                state_data = json.loads(auth_file.read_text(encoding="utf-8"))
                cookies = state_data.get("cookies", [])
                cookies_count = len(cookies)
                key_c = cfg.get("key_cookie")
                if key_c:
                    has_key_cookie = any(c.get("name") == key_c for c in cookies)
                else:
                    has_key_cookie = cookies_count > 0
            except Exception:
                has_key_cookie = False

        # 结合最新巡检结果
        p_info = patrol_platforms.get(pid, {})
        patrol_valid = p_info.get("session_valid", None)

        is_ready = False
        status_text = "未知"
        reason = ""

        if not has_auth_file:
            status_text = "未配置凭证"
            reason = "缺少本地 storageState 文件"
            is_ready = False
        elif patrol_valid is False:
            status_text = "会话失效需重登"
            reason = p_info.get("error") or "真机巡检重定向至登录页"
            is_ready = False
        elif not has_key_cookie:
            status_text = "关键Cookie丢失"
            reason = f"未找到关键鉴权字段 {cfg.get('key_cookie')}"
            is_ready = False
        else:
            status_text = "在线"
            reason = p_info.get("identity") or f"已载入 {cookies_count} 条 Cookie"
            is_ready = True

        if is_ready:
            total_valid += 1
        else:
            all_ready = False

        accounts[pid] = {
            "id": pid,
            "name": cfg["name"],
            "display_name": cfg["display_name"],
            "ready": is_ready,
            "status_text": status_text,
            "reason": reason,
            "has_auth_file": has_auth_file,
            "login_url": cfg["login_url"],
            "last_patrol_at": patrol_data.get("generated_at", ""),
        }

    return {
        "success": True,
        "all_ready": all_ready,
        "valid_count": total_valid,
        "total_count": len(PLATFORM_CONFIGS),
        "accounts": accounts,
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }


def _run_browser_login(platform: str):
    """在后台线程中通过 Playwright 唤起桌面 Headed 浏览器并自动监听同步登录态"""
    from playwright.sync_api import sync_playwright

    cfg = PLATFORM_CONFIGS.get(platform)
    if not cfg:
        return

    profile_dir = PROFILE_BASE / platform
    profile_dir.mkdir(parents=True, exist_ok=True)
    auth_file = AUTH_DIR / cfg["auth_file"]

    logging.info(f"🚀 开始调起桌面浏览器登录出海社媒 [{platform}] (Profile: {profile_dir})")

    # 尝试通知桌面
    try:
        msg = f"正在为 {cfg['display_name']} 调起登录窗口，请在打开的浏览器中完成登录。"
        subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "社媒桌面登录"'], timeout=5)
    except Exception:
        pass

    with sync_playwright() as pw:
        # 必须走新加坡住宅代理
        proxy_cfg = {"server": PROXY_SERVER}

        context = pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            channel="chrome",
            proxy=proxy_cfg,
            viewport={"width": 1280, "height": 850},
            user_agent=UA_REAL,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
            ],
        )

        page = context.pages[0] if context.pages else context.new_page()

        # 如果已有 storage_state，先注入 cookies
        if auth_file.is_file():
            try:
                st = json.loads(auth_file.read_text(encoding="utf-8"))
                if st.get("cookies"):
                    context.add_cookies(st["cookies"])
            except Exception as e:
                logging.warning(f"注入已有凭证失败: {e}")

        # 打开登录页面
        target_url = cfg["login_url"]
        try:
            page.goto(target_url, timeout=45000, wait_until="domcontentloaded")
        except Exception as e:
            logging.warning(f"打开页面超时或发生异常，继续监听: {e}")

        # 循环等待辉哥登录成功（最多等待 300 秒）
        start_t = time.time()
        success = False

        while time.time() - start_t < 300:
            time.sleep(2.5)
            try:
                cookies = context.cookies()
                cur_url = page.url

                # 判定成功逻辑
                key_c = cfg.get("key_cookie")
                has_key = any(c.get("name") == key_c for c in cookies) if key_c else len(cookies) > 10

                logged_in = False
                if platform == "facebook":
                    logged_in = has_key and "/login" not in cur_url and "checkpoint" not in cur_url
                elif platform == "linkedin":
                    logged_in = has_key and "/login" not in cur_url and "authwall" not in cur_url
                elif platform == "x":
                    logged_in = has_key and "flow=login" not in cur_url
                elif platform == "tiktok":
                    logged_in = has_key and "/login" not in cur_url
                elif platform == "whatsapp":
                    has_wa_cookie = any(c.get("name") in ("wa_web_access_token", "wa_ul") for c in cookies)
                    has_chat_ui = page.locator("#pane-side").is_visible() or not page.locator("canvas").is_visible()
                    logged_in = has_wa_cookie and has_chat_ui

                if logged_in:
                    logging.info(f"✅ 检测到 {cfg['name']} 登录成功！正在导出 storageState...")
                    # 导出 storageState 到 ~/.dsh/auth/
                    AUTH_DIR.mkdir(parents=True, exist_ok=True)
                    context.storage_state(path=str(auth_file))
                    auth_file.chmod(0o600)

                    # 同时更新 patrol report 为 session_valid
                    if PATROL_REPORT_FILE.is_file():
                        try:
                            rep = json.loads(PATROL_REPORT_FILE.read_text(encoding="utf-8"))
                            if "platforms" not in rep:
                                rep["platforms"] = {}
                            rep["platforms"][platform] = {
                                "session_valid": True,
                                "identity": f"{cfg['name']} (桌面重新登录同步)",
                                "updated_at": datetime.now().isoformat(),
                            }
                            tmp_rep = PATROL_REPORT_FILE.with_suffix(".json.tmp")
                            tmp_rep.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
                            tmp_rep.replace(PATROL_REPORT_FILE)
                        except Exception as e:
                            logging.warning(f"更新巡检报告失败: {e}")

                    # 弹出通知提示
                    try:
                        succ_msg = f"{cfg['display_name']} 登录态已成功保存并同步！窗口将在3秒后自动关闭。"
                        subprocess.run(["osascript", "-e", f'display notification "{succ_msg}" with title "社媒登录成功"'], timeout=5)
                    except Exception:
                        pass

                    time.sleep(3.0)
                    success = True
                    break
            except Exception as e:
                # 页面可能已被用户手动关闭
                if "Target page, context or browser has been closed" in str(e):
                    logging.info("浏览器已被用户关闭，退出监听。")
                    break
                logging.debug(f"轮询状态异常: {e}")

        try:
            context.close()
        except Exception:
            pass

    with _LOGIN_LOCK:
        _ACTIVE_LOGIN_THREADS.pop(platform, None)
    logging.info(f"社媒登录会话流程结束 [{platform}], success={success}")


def launch_social_login_async(platform: str) -> dict:
    """异步启动桌面浏览器登录"""
    if platform not in PLATFORM_CONFIGS:
        return {"success": False, "error": f"不支持的社媒平台: {platform}"}

    with _LOGIN_LOCK:
        if platform in _ACTIVE_LOGIN_THREADS:
            t = _ACTIVE_LOGIN_THREADS[platform]
            if t.is_alive():
                return {
                    "success": True,
                    "message": f"{PLATFORM_CONFIGS[platform]['display_name']} 桌面登录窗口已在运行中，请在桌面完成操作",
                    "already_running": True,
                }

        t = threading.Thread(target=_run_browser_login, args=(platform,), daemon=True)
        _ACTIVE_LOGIN_THREADS[platform] = t
        t.start()

    return {
        "success": True,
        "message": f"已在 Mac 桌面成功唤起 {PLATFORM_CONFIGS[platform]['display_name']} 登录窗口（新加坡住宅代理链路），完成登录后凭证将自动同步",
        "platform": platform,
    }
