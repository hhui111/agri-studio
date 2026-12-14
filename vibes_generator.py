#!/usr/bin/env python3
"""Vibes.ai 网页生成器：持久化登录，生成图片/视频并下载到本地。

Vibes 当前没有公开开发者 API，因此只使用公开网页控件，不读取或导出 Cookie。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
from pathlib import Path

from playwright.async_api import async_playwright


PROFILE_DIR = Path.home() / ".agri_studio" / "vibes_browser_profile"
DEFAULT_OUT = Path.home() / "LivePortrait" / "matrix_publish" / "ai_media_generation" / "vibes"


async def _context(playwright, headless: bool):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    return await playwright.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE_DIR),
        channel="chrome",
        headless=headless,
        viewport={"width": 1440, "height": 1000},
        accept_downloads=True,
    )


async def login() -> int:
    async with async_playwright() as p:
        context = await _context(p, headless=False)
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://vibes.ai/", wait_until="domcontentloaded")
        print("VIBES_LOGIN_WINDOW_READY", flush=True)
        deadline = time.time() + 600
        while time.time() < deadline:
            if "/projects/" in page.url or await page.get_by_text("项目", exact=True).count():
                print("VIBES_LOGIN_OK", flush=True)
                await context.close()
                return 0
            await asyncio.sleep(2)
        print("VIBES_LOGIN_TIMEOUT", flush=True)
        await context.close()
        return 2


async def generate(mode: str, prompt: str, output: Path, timeout: int) -> dict:
    async with async_playwright() as p:
        # Vibes 在 headless Chrome 中会长期停留“正在生成…”，可见Chrome才返回素材。
        context = await _context(p, headless=False)
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://vibes.ai/", wait_until="domcontentloaded")
        try:
            await page.get_by_role("button", name="新建").wait_for(state="visible", timeout=20000)
        except Exception:
            pass
        if await page.get_by_role("button", name="登录").count():
            await context.close()
            return {"success": False, "error": "Vibes持久化浏览器尚未登录，请运行 vibes_generator.py --login"}
        if not await page.get_by_role("button", name="新建").count():
            await context.close()
            return {"success": False, "error": "Vibes项目页未加载或账号状态失效"}
        await page.get_by_role("button", name="新建").click()
        await page.wait_for_url("**/projects/**", timeout=30000)
        mode_button = page.get_by_role("button", name="视频")
        try:
            await mode_button.wait_for(state="visible", timeout=60000)
        except Exception:
            await page.reload(wait_until="domcontentloaded")
            await mode_button.wait_for(state="visible", timeout=60000)
        await mode_button.click()
        await page.get_by_role("menuitem", name="图片" if mode == "image" else "视频").click()
        box = page.get_by_role("textbox", name="描述图像..." if mode == "image" else "描述视频...")
        await box.fill(prompt)
        await page.get_by_role("button", name="生成").click()
        # 提示词在结果卡片中可能被截断，不能拿完整中文做稳定选择器。
        regenerate = page.get_by_role("button", name=re.compile(r"重新生成|Regenerate", re.I)).first
        try:
            await regenerate.wait_for(state="visible", timeout=timeout * 1000)
        except Exception as exc:
            debug_dir = DEFAULT_OUT / "debug"
            debug_dir.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=str(debug_dir / "latest_failure.png"), full_page=True)
            (debug_dir / "latest_failure.txt").write_text(await page.locator("body").inner_text(), encoding="utf-8")
            await context.close()
            return {"success": False, "error": f"Vibes结果等待超时: {exc}", "debug_dir": str(debug_dir)}
        card = regenerate.locator("xpath=..")
        await card.click()
        download = page.get_by_role("button", name=re.compile(r"Download|下载", re.I))
        async with page.expect_download(timeout=30000) as event:
            await download.click()
        item = await event.value
        output.parent.mkdir(parents=True, exist_ok=True)
        await item.save_as(str(output))
        await context.close()
        return {"success": True, "type": mode, "path": str(output), "provider": "vibes_web"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--login", action="store_true")
    parser.add_argument("--mode", choices=("image", "video"), default="image")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--output", default="")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    if args.login:
        return asyncio.run(login())
    if not args.prompt:
        print(json.dumps({"success": False, "error": "prompt不能为空"}, ensure_ascii=False))
        return 2
    suffix = ".png" if args.mode == "image" else ".mp4"
    output = Path(args.output) if args.output else DEFAULT_OUT / f"vibes_{args.mode}_{int(time.time())}{suffix}"
    result = asyncio.run(generate(args.mode, args.prompt, output, args.timeout))
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result.get("success") else 1


if __name__ == "__main__":
    raise SystemExit(main())
