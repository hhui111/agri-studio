#!/usr/bin/env python3
"""Google Flow (labs.google/fx/tools/flow) 网页视频生成器。

Flow 是谷歌 Veo 的网页工具，无公开开发者 API；这里只用公开网页控件 +
持久化 Chrome 登录档案（不读取/导出 Cookie），与 vibes/grok 生成器同构。

登录态：首次运行 `python flow_generator.py --login`，在弹出的可见 Chrome
里登录 Google 账号，档案落在 ~/.agri_studio/flow_browser_profile。

CLI：
  python flow_generator.py --login                      # 首次登录
  python flow_generator.py --mode video --prompt "..." --output /path/x.mp4
  python flow_generator.py --mode image --prompt "..." --output /path/x.png
结果以最后一行 JSON 打印（与 vibes_generator 一致），供工作台子进程解析。
图片走 Flow 默认工具 Nano Banana；视频再切到 Veo。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import time
from pathlib import Path

from playwright.async_api import async_playwright

FLOW_URL = "https://labs.google/fx/zh/tools/flow"
PROFILE_DIR = Path.home() / ".agri_studio" / "flow_browser_profile"
DEFAULT_OUT = Path.home() / "LivePortrait" / "matrix_publish" / "ai_media_generation" / "flow"


async def _context(playwright, headless: bool):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    real_profile_dir = Path(os.path.realpath(str(PROFILE_DIR)))
    # 清理残留的孤立 Singleton 锁文件，防止因前次异常退出导致 Chrome 启动死锁或报 ProcessSingleton 错误
    for lock in real_profile_dir.glob("Singleton*"):
        try:
            lock.unlink()
        except Exception:
            pass
    # 去掉自动化指纹（--enable-automation / navigator.webdriver），否则 Google 登录会提示
    # 「浏览器应用可能不安全」拒绝登录。
    context = await playwright.chromium.launch_persistent_context(
        user_data_dir=str(real_profile_dir),
        channel="chrome",
        headless=headless,
        viewport={"width": 1440, "height": 1300},
        accept_downloads=True,
        ignore_default_args=["--enable-automation"],
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ],
    )
    try:
        await context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            window.chrome = window.chrome || { runtime: {} };
        """)
    except Exception:
        pass
    return context


async def _is_login_page(page) -> bool:
    """Flow/AI Test Kitchen 登录引导页特征：Google 账号登录页文案或登录 URL。"""
    try:
        url = page.url.lower()
        if "accounts.google.com" in url or "signin" in url or "login" in url:
            return True
        body = await page.locator("body").inner_text(timeout=3000)
        for marker in ("使用 Google 账号登录", "继续前往", "邮箱或电话号码", "Sign in with Google", "Continue to"):
            if marker in body:
                return True
    except Exception:
        pass
    return False


async def _dismiss_overlays(page):
    """清除遮挡交互的背景遮罩、弹窗或导览（如 cdk-overlay-backdrop、新手指引等）。"""
    try:
        await page.evaluate("""() => {
            // 移除 Angular CDK 遮罩及全屏半透明 backdrop
            const backdrops = document.querySelectorAll('.cdk-overlay-backdrop, .shepherd-modal-overlay-container');
            backdrops.forEach(el => el.remove());
            // 尝试关闭可能存在的弹窗关闭按钮
            const closeButtons = document.querySelectorAll('button[aria-label*="close" i], button[aria-label*="关闭" i], mat-dialog-container button');
            for (const btn of closeButtons) {
                if (btn.offsetParent !== null && (btn.innerText.includes('关闭') || btn.innerText.includes('Close') || btn.innerText.includes('知道了'))) {
                    btn.click();
                }
            }
        }""")
    except Exception:
        pass


async def _find_input_box(page):
    """找 Flow 主输入框（编辑器底部 contenteditable 或 textarea「您希望创作什么？」），
    优先匹配含"创作/describe/你想/您希望"占位符与文本的框，再兜底通用选择器与DOM穿透。"""
    # 先清理残留遮罩
    await _dismiss_overlays(page)

    # 1. 优先：含“您希望创作什么”等文本节点相近的输入元素或直接可见可编辑区域
    try:
        js_loc = await page.evaluate_handle("""() => {
            // 检查带占位文本的元素
            const candidates = Array.from(document.querySelectorAll('[contenteditable="true"], [contenteditable="plaintext-only"], textarea, div[role="textbox"]'));
            for (const el of candidates) {
                if (el.offsetParent !== null) {
                    const text = el.innerText || el.getAttribute('placeholder') || el.getAttribute('aria-label') || '';
                    if (/创作|描述|describe|Create|您希望/i.test(text)) {
                        return el;
                    }
                }
            }
            // 兜底：只要可见的第一个可编辑框
            for (const el of candidates) {
                if (el.offsetParent !== null) return el;
            }
            return null;
        }""")
        if js_loc and await js_loc.as_element():
            elem = js_loc.as_element()
            if await elem.is_visible():
                return elem
    except Exception:
        pass

    # 2. 角色定位：textbox
    for role in ("textbox",):
        try:
            locs = page.get_by_role(role)
            for i in range(min(await locs.count(), 10)):
                loc = locs.nth(i)
                try:
                    ph = await loc.get_attribute("placeholder") or await loc.get_attribute("aria-label") or ""
                    inner = await loc.inner_text()
                    if any(k in (ph + inner) for k in ("创作", "描述", "describe", "Create", "您希望")):
                        if await loc.is_visible():
                            return loc
                except Exception:
                    continue
        except Exception:
            pass

    # 3. 通用 DOM 选择器
    for sel in (
        "div[contenteditable='true'][data-placeholder]",
        "[contenteditable='true']",
        "[contenteditable='plaintext-only']",
        "div[role='textbox']",
        "textarea",
        "div.tiptap.ProseMirror",
        ".ql-editor",
        "[data-testid*='prompt']",
        "[data-testid*='input']",
        "*:has-text('您希望创作什么？')",
    ):
        try:
            loc = page.locator(sel).first
            if await loc.count() and await loc.is_visible():
                return loc
        except Exception:
            continue
    return None


async def login() -> int:
    async with async_playwright() as p:
        context = await _context(p, headless=False)
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(FLOW_URL, wait_until="domcontentloaded")
        print("FLOW_LOGIN_WINDOW_READY", flush=True)
        deadline = time.time() + 600
        while time.time() < deadline:
            # 还在 Google 登录引导页（其"邮箱或电话号码"输入框会被误当成 Flow 输入框）→ 继续等
            try:
                if await _is_login_page(page):
                    await asyncio.sleep(2)
                    continue
            except Exception:
                pass
            # 登录成功的标志：离开登录页且出现可用的提示词输入框
            try:
                if await _find_input_box(page) is not None:
                    print("FLOW_LOGIN_OK", flush=True)
                    await context.close()
                    return 0
            except Exception:
                pass
            await asyncio.sleep(2)
        print("FLOW_LOGIN_TIMEOUT", flush=True)
        await context.close()
        return 2


async def _save_media(page, src: str, output: Path, min_bytes: int = 10000) -> int:
    """把 data/blob/http 媒体源落盘，返回字节数。"""
    async def _data_url_to_bytes(data_url: str) -> bytes:
        import base64
        b64 = data_url.split(",", 1)[1]
        return base64.b64decode(b64)

    if src.startswith("data:"):
        output.write_bytes(await _data_url_to_bytes(src))
        return output.stat().st_size
    if src.startswith("blob:"):
        data_url = await page.evaluate(
            """(url) => fetch(url).then(r => r.blob()).then(b => new Promise((resolve, reject) => {
                const reader = new FileReader();
                reader.onloadend = () => resolve(reader.result);
                reader.onerror = reject;
                reader.readAsDataURL(b);
            }))""",
            src,
        )
        output.write_bytes(await _data_url_to_bytes(data_url))
        return output.stat().st_size
    if src.startswith("http"):
        resp = await page.request.get(src)
        if resp.status == 200:
            content = await resp.body()
            if len(content) > min_bytes:
                output.write_bytes(content)
                return len(content)
        raise RuntimeError(f"HTTP 下载无效 status={resp.status}")
    return 0


async def _failure_cards(page) -> list:
    """Flow 生成失败时在媒体格里显示「失败 + 原因」卡片；返回每张卡片的文字。"""
    try:
        return await page.evaluate("""() => Array.from(document.querySelectorAll('div'))
            .filter(d => d.children.length < 12 && /^\\s*(warning\\s*)?失败\\s*\\n/.test(d.innerText || ''))
            .map(d => d.innerText.trim().slice(0, 200))
            .filter((t, i, arr) => arr.indexOf(t) === i)""")
    except Exception:
        return []


async def _new_video_src(page, baseline: set, timeout_ms: int, fail_base: list = None):
    """等待出现基线之外的新 video 源（成品视频）。"""
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        try:
            src = await page.evaluate(
                """(baseline) => {
                    const videos = Array.from(document.querySelectorAll('video'));
                    for (const v of videos) {
                        if (v.src && !baseline.includes(v.src) && v.videoWidth > 100) {
                            return v.src;
                        }
                        // 有的实现用 currentSrc / source 子标签
                        const cs = v.currentSrc;
                        if (cs && !baseline.includes(cs) && v.videoWidth > 100) return cs;
                    }
                    const sources = Array.from(document.querySelectorAll('video source'));
                    for (const s of sources) {
                        if (s.src && !baseline.includes(s.src)) return s.src;
                    }
                    return null;
                }""",
                list(baseline),
            )
            if src:
                return src
        except Exception:
            pass
        if fail_base is not None:
            cards = await _failure_cards(page)
            if len(cards) > len(fail_base):
                new = [c for c in cards if c not in fail_base] or cards
                return "FAILED:" + new[0].replace("\n", " ")
        await asyncio.sleep(3)
    return None


async def _new_image_src(page, baseline: set, timeout_ms: int):
    """等待出现基线之外的新图片源（Nano Banana 成品）。"""
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        try:
            src = await page.evaluate(
                """(baseline) => {
                    const imgs = Array.from(document.querySelectorAll('img'));
                    for (const img of imgs) {
                        const src = img.currentSrc || img.src || '';
                        if (!src || baseline.includes(src)) continue;
                        if ((img.naturalWidth || img.width || 0) > 200 && (img.naturalHeight || img.height || 0) > 200) {
                            return src;
                        }
                    }
                    return null;
                }""",
                list(baseline),
            )
            if src:
                return src
        except Exception:
            pass
        await asyncio.sleep(2)
    return None


async def _radio(page, text: str) -> bool:
    loc = page.locator(f"button[role='radio']:has-text('{text}')").first
    try:
        if await loc.count() and await loc.is_visible():
            await loc.click()
            await page.wait_for_timeout(500)
            return True
    except Exception:
        pass
    return False


async def _pick_model(page, model: str) -> bool:
    """模型下拉：Omni 1.1 Flash / Veo 3.1 - Lite / Fast / Quality。"""
    try:
        trig = page.locator("button[aria-label='选择模型系列']").first
        if not (await trig.count() and await trig.is_visible()):
            return False
        cur = (await trig.inner_text()).strip()
        if model.lower() in cur.lower():
            return True
        await trig.click()
        await page.wait_for_timeout(800)
        item = page.locator("[role=menuitem], [role=menuitemradio], .mat-mdc-menu-item").filter(has_text=model).first
        if await item.count():
            await item.click()
            await page.wait_for_timeout(800)
            cur = (await trig.inner_text()).strip()
            return model.lower() in cur.lower()
        await page.keyboard.press("Escape")
    except Exception:
        pass
    return False


async def _attach_frame(page, chip_text: str, path: Path) -> bool:
    """点「开始/结束」帧位 → 上传媒体内容 → 等这张图上传完 → 按文件名选中 → 添加到提示。

    选择器里会保留上一张选中的图，「添加到提示」可能立刻可点；
    所以先复制成唯一文件名，再按名字选中，避免把上一张图挂到尾帧。
    """
    import shutil, uuid, tempfile
    tag = "first" if chip_text == "开始" else "last"
    uniq = Path(tempfile.gettempdir()) / f"flowframe_{tag}_{uuid.uuid4().hex[:8]}{path.suffix or '.png'}"
    shutil.copyfile(path, uniq)
    try:
        chip = page.locator(f"button.empty-chip:has-text('{chip_text}')").first
        if not await chip.count():
            return False
        await chip.click()
        await page.wait_for_timeout(1500)
        pane = page.locator(".cdk-overlay-pane").filter(has_text="选择画面图像").first
        async with page.expect_file_chooser(timeout=15000) as fc:
            await pane.locator("button:has-text('上传媒体内容')").first.click()
        await (await fc.value).set_files(str(uniq))
        done = False
        for _ in range(120):
            txt = await pane.inner_text()
            if uniq.name in txt and "正在上传" not in txt:
                done = True
                break
            await page.wait_for_timeout(1000)
        if not done:
            raise RuntimeError(f"{chip_text}帧上传超时")
        await pane.get_by_text(uniq.name, exact=True).first.click()
        await page.wait_for_timeout(1500)
        # 点中条目通常直接挂上并关闭选择器；仍开着才点「添加到提示」
        if await pane.count() and await pane.is_visible():
            add = pane.locator("button:has-text('添加到提示')").first
            for _ in range(30):
                if await add.count() and await add.is_enabled(timeout=1000):
                    break
                await page.wait_for_timeout(500)
            await add.click(timeout=5000)
            await page.wait_for_timeout(2000)
        return True
    finally:
        uniq.unlink(missing_ok=True)


async def _frame_slots(page) -> list:
    """返回两个帧位是否已填（填好后显示缩略图，不再显示「开始/结束」）。"""
    return await page.evaluate("""() => {
        const s = document.querySelector("button[aria-label='交换第一帧和最后一帧']");
        if (!s) return [];
        return Array.from(s.parentElement.querySelectorAll('.frame-trigger')).map(
            c => !!c.querySelector('img') && !/开始|结束/.test(c.innerText));
    }""")


async def _attach_references(page, paths: list) -> list:
    """把身份板和声纹送进 Flow。挂不上就返回文件名，调用方停止提交。"""
    import shutil, uuid, tempfile
    missing = []
    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            missing.append(path.name or str(raw))
            continue
        uniq = Path(tempfile.gettempdir()) / f"flowref_{uuid.uuid4().hex[:8]}{path.suffix or '.bin'}"
        shutil.copyfile(path, uniq)
        try:
            inputs = page.locator("input[type='file']")
            if await inputs.count():
                await inputs.last.set_input_files(str(uniq))
            else:
                button = page.locator("button:has-text('上传媒体内容'), button:has-text('添加媒体')").first
                if not await button.count():
                    missing.append(uniq.name)
                    continue
                async with page.expect_file_chooser(timeout=8000) as chooser:
                    await button.click()
                await (await chooser.value).set_files(str(uniq))
            seen = False
            for _ in range(20):
                blob = await page.locator("body").inner_text()
                if uniq.name in blob and "正在上传" not in blob:
                    seen = True
                    break
                await page.wait_for_timeout(500)
            if not seen:
                missing.append(uniq.name)
        except Exception:
            missing.append(path.name)
        finally:
            uniq.unlink(missing_ok=True)
    return missing


async def generate(mode: str, prompt: str, output: Path, timeout: int,
                   aspect: str = "9:16", model: str = "", duration: str = "",
                   count: int = 1, first_frame: str = "", last_frame: str = "",
                   dry_run: bool = False, max_credits: int = 0,
                   ref_images: list = None, ref_audios: list = None) -> dict:
    async with async_playwright() as p:
        # Flow（Veo）网页在 headless 下不稳定，与 vibes 一致用可见 Chrome。
        context = await _context(p, headless=False)
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(FLOW_URL, wait_until="domcontentloaded")
        try:
            await page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass

        # 未登录判断：登录引导页（Google 账号页 / AI Test Kitchen 登录页）
        try:
            if await _is_login_page(page):
                await context.close()
                return {"success": False, "error": "Flow 仍停留在 Google 登录引导页，请运行 flow_generator.py --login 完整走完登录（直到出现提示词输入框）"}
        except Exception:
            pass

        # Flow 主页（项目列表）→ 点「新建项目」进入编辑器（编辑器里才有提示词输入框）
        try:
            new_project = None
            for sel in (
                page.get_by_role("button", name="新建项目"),
                page.get_by_text("新建项目", exact=False).first,
                page.locator("[data-testid*='new-project']"),
                page.locator("[aria-label*='新建项目']"),
            ):
                try:
                    if await sel.count() and await sel.is_visible():
                        new_project = sel
                        break
                except Exception:
                    continue
            if new_project is not None:
                await new_project.click()
                # 等待进入项目编辑器（URL 变 /project/xxx）
                try:
                    await page.wait_for_url(re.compile(r"/project/"), timeout=30000)
                except Exception:
                    pass
                await page.wait_for_timeout(5000)
                # 关闭所有遮挡弹窗/横幅：每日奖励、社区工具引导等
                for _ in range(4):
                    closed_any = False
                    for close_sel in (
                        page.get_by_role("button", name=re.compile(r"close|关闭", re.I)),
                        page.get_by_role("button", name=re.compile(r"Explore Tools")),
                        page.locator("[aria-label='close']"),
                    ):
                        try:
                            if await close_sel.count() and await close_sel.is_visible():
                                await close_sel.first.click()
                                closed_any = True
                                await page.wait_for_timeout(800)
                        except Exception:
                            continue
                    if not closed_any:
                        break
                # 输入框在编辑器底部：滚动到底部确保可见
                try:
                    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    await page.wait_for_timeout(800)
                except Exception:
                    pass
        except Exception:
            pass

        want_image = str(mode or "video").strip().lower() == "image"
        # 记录生成前已有媒体源作为基线
        baseline = set()
        try:
            if want_image:
                baseline = set(await page.evaluate(
                    "() => Array.from(document.querySelectorAll('img')).map(v => v.currentSrc || v.src).filter(Boolean)"
                ))
            else:
                baseline = set(await page.evaluate(
                    "() => Array.from(document.querySelectorAll('video')).map(v => v.src || v.currentSrc).filter(Boolean)"
                ))
        except Exception:
            pass
        fail_base = await _failure_cards(page)

        # 输入提示词：Flow 主输入框（进入编辑器后 SPA 需时间渲染，循环等待）
        box = None
        for _ in range(15):
            box = await _find_input_box(page)
            if box is not None:
                break
            await page.wait_for_timeout(2000)
        if box is None:
            debug_dir = DEFAULT_OUT / "debug"
            debug_dir.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=str(debug_dir / "latest_failure.png"), full_page=True)
            (debug_dir / "latest_failure.txt").write_text(
                await page.locator("body").inner_text(), encoding="utf-8")
            await context.close()
            return {"success": False, "error": "Flow 未找到提示词输入框（页面结构可能已更新）", "debug_dir": str(debug_dir)}

        try:
            await box.scroll_into_view_if_needed()
        except Exception:
            pass
        await box.click()
        await box.fill(prompt)

        # ---- 模式切换 / 画幅 / 模型 / 首尾帧（针对 Google Flow 2026-11 UI）----
        use_frames = (not want_image) and bool(first_frame or last_frame)
        settings_errors = []
        credits = None
        dur_note = ""
        for fp in (first_frame, last_frame):
            if fp and not Path(fp).is_file():
                await context.close()
                return {"success": False, "error": f"帧图片不存在：{fp}", "submitted": False}
        # 1. 如果“智能体”芯片被选中（.agent-mode-chip-checked），先取消它以恢复基础模式
        try:
            agent_checked = page.locator(".agent-mode-chip-checked, button.agent-mode-chip[aria-pressed='true']").first
            if await agent_checked.count() and await agent_checked.is_visible():
                await agent_checked.click()
                await page.wait_for_timeout(800)
        except Exception:
            pass

        # 2. 点击设置触发按钮 (.settings-trigger-button) 展开配置弹窗
        try:
            settings_btn = page.locator(".settings-trigger-button, button[aria-label*='设置触发器']").first
            if await settings_btn.count() and await settings_btn.is_visible():
                await settings_btn.click()
                await page.wait_for_timeout(1000)

                # 3. 切换模式：图片 或 视频
                target_mode = "图片" if want_image else "视频"
                mode_btn = page.locator(
                    f"button[role='radio']:has-text('{target_mode}'), mat-button-toggle:has-text('{target_mode}'), [role='tab']:has-text('{target_mode}')"
                ).first
                if await mode_btn.count() and await mode_btn.is_visible():
                    await mode_btn.click()
                    await page.wait_for_timeout(600)

                # 4. 视频子模式：有首/尾帧走「帧」，否则走「素材」
                if not want_image:
                    await _radio(page, "帧" if use_frames else "素材")

                # 5. 画幅（9:16 竖屏 / 16:9 横屏）
                aspect_btn = page.locator(
                    f"button[role='radio']:has-text('{aspect}'), mat-button-toggle:has-text('{aspect}'), [role='tab']:has-text('{aspect}')"
                ).first
                if await aspect_btn.count() and await aspect_btn.is_visible():
                    await aspect_btn.click()
                    await page.wait_for_timeout(600)

                # 6. 模型 / 时长 / 条数（默认 x1，避免一次扣两条的点数）
                if model and not await _pick_model(page, model):
                    settings_errors.append(f"未能选中模型 {model}")
                if duration and not want_image and not await _radio(page, f"{duration} 秒"):
                    # 有的模型（如帧模式下的 Veo 3.1 - Fast）没有时长选项、固定时长；最终以设置条为准
                    try:
                        opts = await page.locator("button[role='radio']").all_inner_texts()
                    except Exception:
                        opts = []
                    dur_note = f"（面板里没有时长选项：{[o.strip().replace(chr(10), ' ') for o in opts]}）"
                if count:
                    await _radio(page, f"x{int(count)}")
                await page.wait_for_timeout(500)

                # 6b. 读取本次消耗点数（设置浮层里显示「生成将消耗 N 个点数」）
                try:
                    txt = await page.locator(".cdk-overlay-container").inner_text(timeout=2000)
                    m = re.search(r"消耗\s*(\d+)\s*个?点数", txt)
                    if m:
                        credits = int(m.group(1))
                except Exception:
                    pass

                # 7. 关闭设置浮层（按 Escape 键），确保创建按钮不被遮挡
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(800)
        except Exception as e:
            print(f"[Flow] 切换设置警告: {e}")

        async def _abort(msg: str) -> dict:
            debug_dir = DEFAULT_OUT / "debug"
            debug_dir.mkdir(parents=True, exist_ok=True)
            try:
                await page.screenshot(path=str(debug_dir / "latest_failure.png"), full_page=True)
            except Exception:
                pass
            await context.close()
            return {"success": False, "error": msg, "debug_dir": str(debug_dir), "submitted": False}

        # 8. 首帧 / 尾帧上传并核对帧位（不通过不提交，避免白扣点数）
        if use_frames:
            try:
                b = page.locator("button:has-text('开始使用')").first
                if await b.count() and await b.is_visible():
                    await b.click()
                    await page.wait_for_timeout(600)
            except Exception:
                pass
            try:
                if first_frame:
                    await _attach_frame(page, "开始", Path(first_frame))
                if last_frame:
                    await _attach_frame(page, "结束", Path(last_frame))
            except Exception as e:
                return await _abort(f"Flow 首尾帧上传失败：{e}")
            need = [bool(first_frame), bool(last_frame)]
            slots = []
            for _ in range(30):  # 缩略图加载需要几秒，先显示占位图标
                slots = await _frame_slots(page)
                if len(slots) == 2 and all(got or not n for n, got in zip(need, slots)):
                    break
                await page.wait_for_timeout(1000)
            if len(slots) != 2 or any(n and not got for n, got in zip(need, slots)):
                return await _abort(f"Flow 首尾帧未挂上（帧位状态 {slots}），已停止提交")

        refs = [p for p in ((ref_images or []) + (ref_audios or [])) if p]
        for ref in refs:
            if not Path(ref).is_file():
                return await _abort(f"一致性参考文件不存在：{ref}")
        if refs and not want_image:
            missed = await _attach_references(page, refs)
            if missed:
                return await _abort("身份板或声纹没有挂上 Flow，已停止提交：" + "、".join(missed))

        # 9. 提交前核对设置条：模式与画幅必须对
        try:
            trig = (await page.locator(".settings-trigger-button").first.inner_text()).replace("\n", " ")
        except Exception:
            trig = ""
        want_kind = "图片" if want_image else "视频"
        want_crop = "crop_" + aspect.replace(":", "_")
        if trig and (want_kind not in trig or want_crop not in trig):
            settings_errors.append(f"设置条为「{trig}」，期望 {want_kind}/{aspect}")
        if trig and duration and not want_image and f"{duration} 秒" not in trig:
            settings_errors.append(f"设置条为「{trig}」，期望时长 {duration} 秒{dur_note}")
        if max_credits and credits is None:
            settings_errors.append("读不到本次消耗点数，设了点数上限时不盲目提交")
        elif max_credits and credits > max_credits:
            settings_errors.append(f"本次将消耗 {credits} 点，超过上限 {max_credits}")
        if settings_errors:
            res = await _abort("Flow 设置未到位，已停止提交：" + "；".join(settings_errors))
            res["credits"] = credits
            return res

        if dry_run:
            slots = await _frame_slots(page) if use_frames else []
            shot = DEFAULT_OUT / "debug" / "dry_run.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=str(shot))
            await context.close()
            return {"success": True, "dry_run": True, "submitted": False, "settings_bar": trig,
                    "frame_slots": slots, "screenshot": str(shot), "credits": credits}

        async def _click_any(candidates):
            """按候选列表依次尝试点击可见元素（button/text/locator 兜底）。"""
            for cand in candidates:
                try:
                    if isinstance(cand, str):
                        locs = []
                        try:
                            locs.append(page.get_by_text(cand, exact=True).first)
                        except Exception:
                            pass
                        try:
                            locs.append(page.get_by_role("button", name=re.compile(re.escape(cand), re.I)).first)
                        except Exception:
                            pass
                        try:
                            locs.append(page.locator(f"text={cand}").first)
                        except Exception:
                            pass
                        for loc in locs:
                            try:
                                if await loc.count() and await loc.is_visible():
                                    await loc.click()
                                    return True
                            except Exception:
                                continue
                    else:
                        try:
                            if await cand.count() and await cand.is_visible():
                                await cand.click()
                                return True
                        except Exception:
                            continue
                except Exception:
                    continue
            return False

        # 清理残留遮罩，确保点击顺畅
        await _dismiss_overlays(page)

        # 提交：点「创建」按钮（编辑器底部 arrow_forward 图标 / 创建 / Create / Generate）
        clicked = await _click_any([
            page.locator("button:has(mat-icon:has-text('arrow_forward')), button:has-text('arrow_forward'), [aria-label*='arrow_forward']").first,
            page.locator("button:has(mat-icon:has-text('send')), button:has-text('send'), [aria-label*='send']").first,
            page.get_by_role("button", name=re.compile(r"创建", re.I)).first,
            page.get_by_role("button", name=re.compile(r"Create|Generate|Submit", re.I)).first,
            page.locator("button[aria-label*='创建'], button[aria-label*='生成'], button[aria-label*='Create']").first,
            page.get_by_text("创建", exact=True).first,
            page.locator("button[type='submit']").first,
        ])
        if not clicked:
            # 尝试通过 DOM 寻找位于输入框同容器内部或相邻的提交按钮
            try:
                clicked_js = await page.evaluate("""() => {
                    const btns = Array.from(document.querySelectorAll('button'));
                    for (const b of btns) {
                        const txt = (b.innerText || b.getAttribute('aria-label') || '').toLowerCase();
                        if (txt.includes('arrow_forward') || txt.includes('创建') || txt.includes('generate') || txt.includes('create') || txt.includes('send')) {
                            b.click();
                            return true;
                        }
                    }
                    return false;
                }""")
                if clicked_js:
                    clicked = True
            except Exception:
                pass

        if not clicked:
            # 兜底：键盘组合键提交（很多富文本框支持 Ctrl+Enter 或 Enter 提交）
            try:
                await box.press("Control+Enter")
            except Exception:
                pass
            try:
                await box.press("Meta+Enter")
            except Exception:
                pass
            try:
                await box.press("Enter")
            except Exception:
                pass

        # 等待成品出现
        if want_image:
            src = await _new_image_src(page, baseline, timeout * 1000)
        else:
            src = await _new_video_src(page, baseline, timeout * 1000, fail_base)
        if src and src.startswith("FAILED:"):
            debug_dir = DEFAULT_OUT / "debug"
            debug_dir.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=str(debug_dir / "latest_failure.png"), full_page=True)
            await context.close()
            return {"success": False, "submitted": True, "credits": credits,
                    "error": "Flow 生成失败：" + src[len("FAILED:"):], "debug_dir": str(debug_dir)}
        if not src:
            debug_dir = DEFAULT_OUT / "debug"
            debug_dir.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=str(debug_dir / "latest_failure.png"), full_page=True)
            (debug_dir / "latest_failure.txt").write_text(
                await page.locator("body").inner_text(), encoding="utf-8")
            await context.close()
            kind = "图片" if want_image else "视频"
            return {"success": False, "error": f"Flow {kind}结果等待超时（{timeout}s）", "debug_dir": str(debug_dir)}

        if not want_image:
            try:
                await page.wait_for_function(
                    """(src) => {
                        const vs = Array.from(document.querySelectorAll('video'));
                        return vs.some(v => (v.src === src || v.currentSrc === src) && v.readyState >= 2);
                    }""",
                    src, timeout=60000,
                )
            except Exception:
                pass

        output.parent.mkdir(parents=True, exist_ok=True)
        min_bytes = 5000 if want_image else 10_000
        n = await _save_media(page, src, output, min_bytes=min_bytes)
        await context.close()
        if n < min_bytes or not output.exists():
            kind = "图片" if want_image else "视频"
            return {"success": False, "error": f"Flow {kind}下载内容无效（{n} 字节）"}
        if want_image:
            return {"success": True, "type": "image", "path": str(output), "provider": "google_flow", "model": "nano-banana-flow", "aspect": aspect, "credits": credits}
        return {"success": True, "type": "video", "path": str(output), "provider": "google_flow",
                "model": model or "veo-flow-web", "aspect": aspect, "credits": credits,
                "first_frame": first_frame or None, "last_frame": last_frame or None}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--login", action="store_true")
    parser.add_argument("--mode", choices=("video", "image"), default="video")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--output", default="")
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument("--aspect", choices=("9:16", "16:9"), default="9:16")
    parser.add_argument("--model", default="", help="Omni 1.1 Flash / Veo 3.1 - Lite / Veo 3.1 - Fast / Veo 3.1 - Quality")
    parser.add_argument("--duration", choices=("", "4", "6", "8", "10"), default="")
    parser.add_argument("--count", type=int, choices=(1, 2, 3, 4), default=1)
    parser.add_argument("--first-frame", default="")
    parser.add_argument("--last-frame", default="")
    parser.add_argument("--dry-run", action="store_true", help="走完设置与首尾帧核对，不点生成")
    parser.add_argument("--max-credits", type=int, default=0, help="本次消耗点数超过此值就不提交；0 表示不限")
    parser.add_argument("--ref-image", action="append", default=[], help="角色身份板，可重复")
    parser.add_argument("--ref-audio", action="append", default=[], help="角色首句声纹，可重复")
    args = parser.parse_args()
    if args.login:
        return asyncio.run(login())
    if not args.prompt:
        print(json.dumps({"success": False, "error": "prompt不能为空"}, ensure_ascii=False))
        return 2
    if args.output:
        output = Path(args.output)
    elif args.mode == "image":
        output = DEFAULT_OUT / f"flow_image_{int(time.time())}.png"
    else:
        output = DEFAULT_OUT / f"flow_video_{int(time.time())}.mp4"
    result = asyncio.run(generate(args.mode, args.prompt, output, args.timeout,
                                  aspect=args.aspect, model=args.model, duration=args.duration,
                                  count=args.count, first_frame=args.first_frame, last_frame=args.last_frame,
                                  dry_run=args.dry_run, max_credits=args.max_credits,
                                  ref_images=args.ref_image, ref_audios=args.ref_audio))
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
