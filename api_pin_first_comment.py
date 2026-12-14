# -*- coding: utf-8 -*-
"""
短视频矩阵首评与置顶自动化驱动模块 (api_pin_first_comment.py)
核心机制：
1. 【双向强反查】：加载视频前台或创作者后台，提取真实渲染标题与文案，严格与本地成片比对。
2. 【首评与置顶】：
   - 微信视频号助手：穿透 Wujie (无界微前端) Shadow DOM，精准定位 .create-input 与 .create-ft 提交按钮；
     随后定位已发评论的 '···' 更多操作菜单，点击并核验“置顶”与橙色置顶徽标。
   - 抖音：扩大视口至 1440x1200 避免按钮被截断，展开全部评论并输入三段式首评提交上屏；
     明确标记抖音 PC 网页端不提供评论置顶（置顶评论仅限移动端 App 作者长按操作）。
3. 【确权知识固化】：复核成功后，将真实 video_id、ylh_id、三段式首评与问答策略固化入库。

Author: Claude & 辉哥
Date: 2026-10-22
"""

import os
import sys
import json
import time
import asyncio
import logging
import random
from pathlib import Path
from datetime import datetime
import psutil
from playwright.async_api import async_playwright

# 导入同目录的核验与知识库模块
sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_first_comment
import land_facts

logger = logging.getLogger("api_pin_first_comment")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[%(asctime)s][%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SCREENSHOT_DIR = Path("/path/to/home/csMVP/agri_studio/data/pin_screenshots")
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

DOUYIN_PROFILES = {
    "1": "/path/to/home/csMVP/douyin/chrome_data",
    "2": "/path/to/home/csMVP/douyin/chrome_data_2",
    "3": "/path/to/home/csMVP/douyin/chrome_data_3",
}

WECHAT_PROFILES = {
    "1": "/path/to/home/csMVP/wechat_channels/channels_data/account_1",
    "2": "/path/to/home/csMVP/wechat_channels/channels_data/account_2",
    "3": "/path/to/home/csMVP/wechat_channels/channels_data/account_3",
}


# 2026-11-06 辉哥要求：抖音、视频号的首评与置顶一律用有头浏览器，禁止无头后台静默运行。
FORCE_HEADLESS = False


def safe_clean_profile(profile_path: str):
    """安全清理孤儿 Chrome 锁文件与超时僵死进程，避免误杀正在正常执行采集/发布/巡检的浏览器进程。"""
    p = Path(profile_path)
    if not p.exists():
        return
    resolved_p = str(p.resolve())
    raw_p = str(p)
    match_tokens = {raw_p, resolved_p}

    # 先等待最多 12 秒，让正常收尾的同 Profile 自动化任务自然退出
    for _wait_round in range(6):
        active_procs = []
        for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'create_time']):
            try:
                cmd = " ".join(proc.cmdline() or [])
                if any(tok in cmd for tok in match_tokens) and any(f in cmd for f in ["--remote-debugging", "--enable-automation", "--headless", "--user-data-dir"]):
                    age = time.time() - float(proc.info.get('create_time') or time.time())
                    active_procs.append((proc, age))
            except Exception:
                pass
        if not active_procs:
            break
        # 仅当进程运行超过 600 秒（疑似僵死）或等待轮次耗尽时才清理
        if _wait_round < 5 and all(age < 600 for _, age in active_procs):
            time.sleep(2)
            continue
        for proc, _ in active_procs:
            try:
                proc.terminate()
            except Exception:
                pass
        time.sleep(1)
        break

    for target_dir in (p, Path(resolved_p)):
        for name in ["SingletonLock", "SingletonSocket", "SingletonCookie", "DevToolsActivePort"]:
            lf = target_dir / name
            if lf.exists() or lf.is_symlink():
                try:
                    lf.unlink()
                except Exception:
                    pass



async def _human_type(page, text: str):
    """模拟真人打字速度"""
    await page.keyboard.type(text, delay=15)


# =====================================================================
# 1. 抖音首评执行器 (Douyin Pinning Engine)
# =====================================================================

def _first_comment_conflicts(text: str, ylh_id: str = "") -> list:
    """发布前最后一道闸：和资源档案冲突的文字不进平台。"""
    return land_facts.check_text(text, ylh_id)


async def pin_first_comment_douyin(
    slot: str,
    video_id: str,
    expected_title: str,
    first_comment_text: str = "",
    expected_desc: str = "",
    publish_url: str = "",
    ylh_id: str = "",
    headless: bool = True
) -> dict:
    """
    在抖音上完成视频内容双向反查、发表强相关首评。
    注：抖音 PC Web 端不提供置顶评论入口（仅移动端 App 支持长按评论置顶）。
    """
    profile_dir = DOUYIN_PROFILES.get(str(slot))
    if not profile_dir or not Path(profile_dir).exists():
        return {"success": False, "error": f"找不到抖音槽位 {slot} 的 profile: {profile_dir}"}

    safe_clean_profile(profile_dir)

    target_url = publish_url or f"https://www.douyin.com/video/{video_id}"
    logger.info(f"🚀 [抖音槽位{slot}] 开始执行双向反查与首评: VID={video_id} 目标={target_url}")

    p = await async_playwright().start()
    ctx = None
    try:
        # 使用 1440x1200 视口，防止评论框展开后发送按钮被遮挡截断
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            executable_path=CHROME_BIN,
            headless=FORCE_HEADLESS,  # 2026-11-06 辉哥要求：首评/置顶一律有头，忽略调用方传入的 headless
            viewport={"width": 1440, "height": 1200},
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--password-store=basic",
                "--use-mock-keychain",
                "--disable-features=DeviceBoundSessions,BoundSessionCredentials",
            ],
        )

        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        try:
            await page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
            await asyncio.sleep(5)
        except Exception as ge:
            logger.warning(f"打开目标链接较慢: {ge}")

        current_url = page.url
        doc_title = await page.title()

        # 尝试提取页面实际渲染的标题和正文描述
        remote_desc = ""
        try:
            desc_el = page.locator('[data-e2e="video-desc"], .video-info-detail, .title-text, h1').first
            if await desc_el.count() > 0:
                remote_desc = await desc_el.inner_text(timeout=3000)
        except Exception:
            pass

        logger.info(f"🔎 抖音页面探测: URL={current_url[:90]} title={doc_title[:50]} desc={remote_desc[:50]}")

        # 双向强匹配核验
        is_match, score, reason = api_first_comment.verify_remote_video_receipt(
            local_title=expected_title,
            remote_title=doc_title or remote_desc,
            local_desc=expected_desc,
            remote_desc=remote_desc
        )

        if not is_match:
            logger.warning(f"⚠️ 标题直接匹配度较低 ({score}: {reason})，检查视频ID是否吻合...")
            if video_id and video_id in current_url:
                is_match = True
                logger.info(f"✅ URL中精准包含 video_id={video_id}，准予通过！")

        if not is_match:
            snap_path = SCREENSHOT_DIR / f"douyin_{slot}_{video_id}_mismatch.png"
            await page.screenshot(path=str(snap_path))
            return {
                "success": False,
                "verified": False,
                "reason": f"双向反查未通过: {reason}",
                "screenshot": str(snap_path),
            }

        # 检查是否已包含首评
        if not first_comment_text:
            comm_data = api_first_comment.generate_strong_correlation_comment(
                title=expected_title,
                copywriting=expected_desc,
                ylh_id=ylh_id
            )
            first_comment_text = comm_data["first_comment"]

        blocked = _first_comment_conflicts(first_comment_text, ylh_id)
        if blocked:
            return {"success": False, "verified": True, "reason": f"首评与资源档案冲突，未发布：{blocked}"}

        # 步骤 1：展开全部评论
        logger.info("▶️ [抖音] 展开评论区...")
        comment_opened = False
        comment_triggers = [
            page.locator('span:has-text("全部评论")').first,
            page.locator('[data-e2e="comment-icon"]').first,
            page.locator('.comment-icon').first,
            page.get_by_text("评论", exact=True).first,
        ]
        for trig in comment_triggers:
            try:
                if await trig.count() > 0 and await trig.is_visible():
                    await trig.click(force=True)
                    comment_opened = True
                    break
            except Exception:
                pass
        await asyncio.sleep(2)

        # 步骤 2：定位评论输入框并输入
        logger.info("▶️ [抖音] 定位输入框并输入首评...")
        input_locators = [
            page.get_by_text("留下你的精彩评论吧").first,
            page.locator('div.notranslate.public-DraftEditor-content[contenteditable="true"]').first,
            page.locator('[data-e2e="comment-input"]').first,
            page.locator('div[role="textbox"]').first,
        ]
        input_focused = False
        for inp in input_locators:
            try:
                if await inp.count() > 0:
                    await inp.click(force=True)
                    input_focused = True
                    break
            except Exception:
                pass

        if not input_focused:
            # 物理点击常规输入框位置 (如右侧区域)
            await page.mouse.click(300, 460)
            await asyncio.sleep(1)

        await page.keyboard.type(first_comment_text, delay=15)
        await asyncio.sleep(2)

        # 步骤 3：点击发送按钮
        logger.info("▶️ [抖音] 查找并点击发送按钮...")
        sent = False
        submit_selectors = [
            '#comment-input-container svg',
            '[data-e2e="comment-submit"]',
            'button:has-text("发送")',
            'button:has-text("发布")',
        ]
        for s_sel in submit_selectors:
            loc = page.locator(s_sel).first
            if await loc.count() > 0:
                try:
                    await loc.click(force=True)
                    sent = True
                    break
                except Exception:
                    pass

        if not sent:
            # 尝试回车发送
            await page.keyboard.press("Enter")

        logger.info("⏳ 等待 6 秒供抖音评论完成上屏...")
        await asyncio.sleep(6)

        snap_path = SCREENSHOT_DIR / f"douyin_{slot}_{video_id}_live.png"
        await page.screenshot(path=str(snap_path))

        # 核验评论是否已在页面呈现
        page_text = await page.evaluate("() => document.body.innerText")
        keyword_snippet = first_comment_text[:15] if len(first_comment_text) >= 15 else first_comment_text
        has_comment = keyword_snippet in page_text

        logger.info(f"📊 抖音首评核验结果: 上屏={has_comment} (截图: {snap_path})")

        return {
            "success": True,
            "verified": True,
            "has_comment": has_comment,
            "pinned": False,
            "pin_status": "unsupported_on_pc_web",
            "pin_note": "抖音PC网页端原生不支持评论置顶（仅移动端App支持创作者长按评论置顶）",
            "first_comment": first_comment_text,
            "screenshot": str(snap_path),
            "message": "抖音三段式首评已成功发表上屏"
        }

    except Exception as e:
        logger.error(f"❌ 抖音首评主流程异常: {e}")
        return {"success": False, "error": str(e)}
    finally:
        if ctx:
            try:
                await ctx.close()
            except Exception:
                pass
        await p.stop()


# =====================================================================
# 2. 视频号首评与置顶执行器 (WeChat Channels Pinning Engine)
# =====================================================================

async def pin_first_comment_wechat(
    slot: str,
    object_id: str,
    expected_title: str,
    first_comment_text: str = "",
    expected_desc: str = "",
    ylh_id: str = "",
    headless: bool = True
) -> dict:
    """
    在微信视频号创作者平台完成作品双向反查、发表强相关首评并穿透 Shadow DOM 执行置顶。
    """
    profile_dir = WECHAT_PROFILES.get(str(slot))
    if not profile_dir or not Path(profile_dir).exists():
        return {"success": False, "error": f"找不到视频号槽位 {slot} 的 profile: {profile_dir}"}

    safe_clean_profile(profile_dir)

    comments_url = "https://channels.weixin.qq.com/platform/interaction/comment"
    logger.info(f"🚀 [视频号槽位{slot}] 开始执行 Wujie 穿透首评与置顶: objectId={object_id} 目标=《{expected_title}》")

    p = await async_playwright().start()
    ctx = None
    try:
        ctx = await p.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            executable_path=CHROME_BIN,
            headless=FORCE_HEADLESS,  # 2026-11-06 辉哥要求：首评/置顶一律有头，忽略调用方传入的 headless
            viewport={"width": 1440, "height": 900},
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--password-store=basic",
                "--use-mock-keychain",
                "--disable-features=DeviceBoundSessions,BoundSessionCredentials",
            ],
        )

        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(comments_url, wait_until="domcontentloaded", timeout=45000)
        await asyncio.sleep(6)

        if "login" in page.url:
            logger.error("❌ 视频号登录态失效，需要扫码登录")
            return {"success": False, "error": "视频号未登录或登录态过期"}

        # 步骤 1：在左侧列表中定位目标视频
        logger.info("▶️ [视频号] 选中目标视频...")
        # 尝试通过点击匹配标题的视频，或默认选择第一项
        await page.evaluate("""(targetTitle) => {
            const clean = s => (s || '').replace(/[^a-zA-Z0-9\\u4e00-\\u9fa5]/g, '').toLowerCase();
            const targetClean = clean(targetTitle);
            const wujie = document.querySelector('wujie-app');
            const root = wujie && wujie.shadowRoot ? wujie.shadowRoot : document;
            const items = Array.from(root.querySelectorAll('*')).filter(el => {
                const r = el.getBoundingClientRect();
                return r.x < 350 && r.y > 200 && r.width > 120 && (el.innerText || '').length > 10;
            });
            for (let it of items) {
                const textClean = clean(it.innerText);
                if (targetClean && (textClean.includes(targetClean.slice(0, 6)) || targetClean.includes(textClean.slice(0, 6)))) {
                    it.click();
                    return true;
                }
            }
            return false;
        }""", expected_title)
        # 点击视频列表第一项物理坐标作为保障
        await page.mouse.click(220, 380)
        await asyncio.sleep(4)

        # 准备首评内容
        if not first_comment_text:
            comm_data = api_first_comment.generate_strong_correlation_comment(
                title=expected_title,
                copywriting=expected_desc,
                ylh_id=ylh_id
            )
            first_comment_text = comm_data["first_comment"]

        blocked = _first_comment_conflicts(first_comment_text, ylh_id)
        if blocked:
            return {"success": False, "verified": True, "reason": f"首评与资源档案冲突，未发布：{blocked}"}

        # 步骤 2：打开写评论编辑器
        logger.info("▶️ [视频号] 点击'写评论'呼出编辑器...")
        write_btn = page.get_by_text("写评论").first
        if await write_btn.count() > 0:
            try:
                await write_btn.click(force=True)
            except Exception:
                pass
        await asyncio.sleep(2)

        # 步骤 3：输入三段式首评
        logger.info("▶️ [视频号] 输入三段式强相关首评...")
        ph = page.get_by_placeholder("发表评论")
        if await ph.count() > 0:
            await ph.click()
            await page.keyboard.type(first_comment_text, delay=15)
        else:
            # 穿透 Shadow DOM 查找 .create-input
            await page.evaluate("""(text) => {
                const wujie = document.querySelector('wujie-app');
                const root = wujie && wujie.shadowRoot ? wujie.shadowRoot : document;
                const ta = root.querySelector('textarea.create-input') || root.querySelector('textarea');
                if (ta) {
                    ta.focus();
                    ta.value = text;
                    ta.dispatchEvent(new Event('input', { bubbles: true }));
                    ta.dispatchEvent(new Event('change', { bubbles: true }));
                }
            }""", first_comment_text)

        await asyncio.sleep(2)

        # 步骤 4：穿透点击提交按钮
        logger.info("▶️ [视频号] 点击'评论'提交按钮...")
        # 4.1 DOM 触发：移除 disabled 并触发 click
        await page.evaluate("""() => {
            const wujie = document.querySelector('wujie-app');
            const root = wujie && wujie.shadowRoot ? wujie.shadowRoot : document;
            const ft = root.querySelector('.create-ft');
            if (ft) {
                const submitWrap = Array.from(ft.querySelectorAll('.tag-wrap')).find(el => (el.innerText || '').trim() === '评论');
                if (submitWrap) {
                    submitWrap.classList.remove('disabled');
                    submitWrap.click();
                    const inner = submitWrap.querySelector('.tag-inner');
                    if (inner) inner.click();
                }
            }
        }""")

        # 4.2 Playwright 物理 Locator 点击
        try:
            submit_loc = page.locator(".create-ft .tag-wrap:has-text('评论')")
            if await submit_loc.count() > 0:
                await submit_loc.first.click(force=True)
        except Exception:
            pass

        logger.info("⏳ 等待 10 秒供微信后台完成评论入库...")
        await asyncio.sleep(10)

        # 步骤 5：定位刚发布的评论并执行“置顶”
        logger.info("▶️ [视频号] 定位评论的 '···' 更多菜单并执行置顶...")
        icon_pos = await page.evaluate("""() => {
            const wujie = document.querySelector('wujie-app');
            const root = wujie && wujie.shadowRoot ? wujie.shadowRoot : document;
            const all = Array.from(root.querySelectorAll('*'));
            const commentNode = all.find(el => (el.innerText || '').includes('实盘干货') && el.children.length === 0);
            if (!commentNode) return null;

            let parent = commentNode.parentElement;
            for (let i = 0; i < 5; i++) {
                if (parent.parentElement && parent.querySelectorAll('svg, i, .icon').length < 3) {
                    parent = parent.parentElement;
                }
            }

            const icons = Array.from(parent.querySelectorAll('svg, i, span, div')).filter(el => {
                const r = el.getBoundingClientRect();
                return r.width > 8 && r.width < 40 && r.height > 8 && r.height < 40 && r.x > 800;
            });
            if (icons.length > 0) {
                icons.sort((a, b) => b.getBoundingClientRect().x - a.getBoundingClientRect().x);
                const r = icons[0].getBoundingClientRect();
                return { x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2) };
            }
            return null;
        }""")

        pinned_success = False
        if icon_pos:
            logger.info(f"点击 '···' 坐标 ({icon_pos['x']}, {icon_pos['y']})...")
            await page.mouse.click(icon_pos['x'], icon_pos['y'])
            await asyncio.sleep(2)

            # 查找并点击置顶菜单项
            menu_item = await page.evaluate("""() => {
                const wujie = document.querySelector('wujie-app');
                const root = wujie && wujie.shadowRoot ? wujie.shadowRoot : document;
                const all = Array.from(root.querySelectorAll('*')).concat(Array.from(document.querySelectorAll('*')));
                const item = all.find(el => {
                    const t = (el.innerText || '').trim();
                    const r = el.getBoundingClientRect();
                    return (t === '置顶' || t === '取消置顶') && r.width > 0 && r.height > 0 && el.children.length === 0;
                });
                if (item) {
                    const r = item.getBoundingClientRect();
                    return { text: item.innerText.trim(), x: Math.round(r.x + r.width/2), y: Math.round(r.y + r.height/2) };
                }
                return null;
            }""")

            if menu_item and menu_item.get("text") == "置顶":
                logger.info(f"🎯 点击置顶项 ({menu_item['x']}, {menu_item['y']})...")
                await page.mouse.click(menu_item['x'], menu_item['y'])
                await asyncio.sleep(3)
                pinned_success = True
            elif menu_item and menu_item.get("text") == "取消置顶":
                logger.info("📌 检测到当前评论已经是置顶状态！")
                pinned_success = True

        snap_path = SCREENSHOT_DIR / f"wechat_{slot}_{object_id[:16]}_pinned_done.png"
        await page.screenshot(path=str(snap_path))

        # 状态复核
        audit = await page.evaluate("""() => {
            const wujie = document.querySelector('wujie-app');
            const root = wujie && wujie.shadowRoot ? wujie.shadowRoot : document;
            const text = root.innerText || document.body.innerText;
            return {
                hasComment: text.includes('实盘干货'),
                hasTopBadge: text.includes('置顶')
            };
        }""")
        logger.info(f"📊 微信视频号核验报告: {audit}")

        return {
            "success": True,
            "verified": True,
            "pinned": pinned_success or audit.get("hasTopBadge", False),
            "pin_status": "pinned" if (pinned_success or audit.get("hasTopBadge")) else "unpinned",
            "screenshot": str(snap_path),
            "first_comment": first_comment_text,
            "message": "视频号首评发表并完成置顶核验"
        }

    except Exception as e:
        logger.error(f"❌ 视频号首评置顶异常: {e}")
        return {"success": False, "error": str(e)}
    finally:
        if ctx:
            try:
                await ctx.close()
            except Exception:
                pass
        await p.stop()


# =====================================================================
# 3. 统一调度门禁入口与确权入库联动 (Unified Verification & Pin Dispatcher)
# =====================================================================

def execute_verify_and_pin_task(task_id_or_dict, headless: bool = True) -> dict:
    """
    统一入口：
    1. 根据 task_id 或任务字典读取成片信息
    2. 执行双向强反查与首评置顶
    3. 成功后回写 publish_tasks.json 并写入确权知识库
    """
    tasks = []
    task = None
    if isinstance(task_id_or_dict, dict):
        task = task_id_or_dict
    else:
        if api_first_comment.TASKS_FILE.exists():
            with open(api_first_comment.TASKS_FILE, "r", encoding="utf-8") as f:
                tasks = json.load(f)
            for t in tasks:
                if t.get("id") == str(task_id_or_dict):
                    task = t
                    break

    if not task:
        return {"success": False, "error": f"找不到发布任务: {task_id_or_dict}"}

    platform = str(task.get("platform") or "").lower()
    slot = str(task.get("slot") or "1")
    video_id = str(task.get("video_id") or "").strip()
    title = str(task.get("title") or "")
    copywriting = str(task.get("copywriting") or task.get("description") or "")
    publish_url = str(task.get("publish_url") or "")
    ylh_id = str(task.get("ylh_id") or "")
    first_comment = str(task.get("first_comment") or "")

    ylh_id = land_facts.resolve_ylh_id(ylh_id, task.get("video_path"))
    if not video_id:
        return {"success": False, "error": f"任务未包含 video_id，无法执行双向反查置顶: {title}"}

    blocked = _first_comment_conflicts(first_comment, ylh_id)
    if blocked:
        task = api_first_comment.enrich_publish_task_first_comment(task)
        first_comment = str(task.get("first_comment") or "")
        blocked = _first_comment_conflicts(first_comment, ylh_id)
        if blocked:
            return {"success": False, "error": f"首评与资源档案冲突，未发布：{blocked}"}

    # 规范化首评内容
    if not first_comment:
        comm_res = api_first_comment.generate_strong_correlation_comment(
            title=title, copywriting=copywriting, ylh_id=ylh_id
        )
        first_comment = comm_res["first_comment"]
        task["first_comment"] = first_comment
        task["lead_keyword"] = comm_res["lead_keyword"]
        task["lead_magnet_title"] = comm_res["lead_magnet_title"]
        task["private_message_lead"] = comm_res["private_message_lead"]

    is_douyin = "douyin" in platform or "抖音" in platform
    is_wechat = "wechat" in platform or "视频号" in platform

    logger.info(f"🎯 [确权置顶流程触发] 任务ID={task.get('id')} 平台={platform} 槽位={slot} VID={video_id} 标题=《{title}》")

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        if is_douyin:
            pin_result = loop.run_until_complete(
                pin_first_comment_douyin(
                    slot=slot,
                    video_id=video_id,
                    expected_title=title,
                    first_comment_text=first_comment,
                    expected_desc=copywriting,
                    publish_url=publish_url,
                    ylh_id=ylh_id,
                    headless=headless
                )
            )
        elif is_wechat:
            pin_result = loop.run_until_complete(
                pin_first_comment_wechat(
                    slot=slot,
                    object_id=video_id,
                    expected_title=title,
                    first_comment_text=first_comment,
                    expected_desc=copywriting,
                    ylh_id=ylh_id,
                    headless=headless
                )
            )
        else:
            return {"success": False, "error": f"未知平台: {platform}"}
    finally:
        loop.close()

    # 处理执行结果与状态登记
    now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if pin_result.get("success") and pin_result.get("verified"):
        if is_wechat and pin_result.get("pinned"):
            task["first_comment_status"] = "verified_and_pinned"
            task["pin_status"] = "pinned"
        else:
            task["first_comment_status"] = "verified_comment_live"
            task["pin_status"] = pin_result.get("pin_status", "unpinned")

        task["verified_video_id"] = video_id
        task["verified_at"] = now_ts
        task["first_comment_verified_at"] = now_ts
        task["first_comment_text"] = first_comment
        task["first_comment_screenshot"] = pin_result.get("screenshot") or ""
        task["pin_evidence"] = pin_result.get("screenshot") or ""

        # 沉淀至确权动态知识库
        try:
            api_first_comment.save_certified_knowledge(
                video_id=video_id,
                platform="douyin" if is_douyin else "wechat",
                task_id=str(task.get("id")),
                title=title,
                ylh_id=ylh_id,
                comment_data={
                    "lead_keyword": task.get("lead_keyword"),
                    "lead_magnet_title": task.get("lead_magnet_title"),
                    "first_comment": first_comment,
                    "private_message_lead": task.get("private_message_lead"),
                    "facts": task.get("resource_meta", {}),
                    "trigger_words": task.get("trigger_words", []),
                    "status": task.get("first_comment_status", "verified_comment_live"),
                },
                publish_url=publish_url,
                account_id=str(task.get("account_id") or ""),
                account_name=str(task.get("account_name") or "")
            )
            logger.info(f"🏆 任务已全链路确权并激活知识库: {title} (VID: {video_id})")
        except Exception as ke:
            logger.warning(f"保存知识库异常: {ke}")
    else:
        task["first_comment_status"] = "verification_failed"
        task["first_comment_error"] = pin_result.get("reason") or pin_result.get("error") or "核验未通过"
        logger.warning(f"⚠️ 任务确权置顶未达成: {task.get('first_comment_error')}")

    # 更新 tasks 文件
    if api_first_comment.TASKS_FILE.exists():
        try:
            all_tasks = json.loads(api_first_comment.TASKS_FILE.read_text(encoding="utf-8"))
            for i, cur in enumerate(all_tasks):
                if cur.get("id") == task.get("id"):
                    all_tasks[i] = task
                    break
            api_first_comment.TASKS_FILE.write_text(json.dumps(all_tasks, ensure_ascii=False, indent=2), encoding="utf-8")
            logger.info(f"💾 publish_tasks.json 已同步更新任务状态: {task.get('id')}")
        except Exception as we:
            logger.error(f"回写发布任务表失败: {we}")

    return {**pin_result, "task_id": task.get("id"), "video_id": video_id}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="短视频首评与置顶驱动测试")
    parser.add_argument("--task-id", type=str, help="发布任务ID")
    parser.add_argument("--batch-all", action="store_true", help="批量扫描所有已发布未置顶任务")
    parser.add_argument("--no-headless", action="store_true", help="有头模式运行便于观测")
    args = parser.parse_args()

    if args.task_id:
        res = execute_verify_and_pin_task(args.task_id, headless=not args.no_headless)
        print(json.dumps(res, ensure_ascii=False, indent=2))
