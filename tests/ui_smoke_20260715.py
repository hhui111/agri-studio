#!/usr/bin/env python3
"""Headless browser smoke test for all 8899 top-level and child tabs."""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


BASE = "http://127.0.0.1:8899/"
SCREENSHOT = Path("/tmp/agri_studio_ui_smoke_20260715.png")


def main():
    console_errors = []
    page_errors = []
    results = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.goto(BASE, wait_until="networkidle", timeout=30_000)
        page.wait_for_selector(".tab-nav .tab-btn", timeout=10_000)

        config = page.evaluate("() => window.TABS_CONFIG")
        for parent in config:
            for sub in parent.get("subtabs", []):
                page.evaluate(
                    "([parentId, subId]) => window.switchSubTab(parentId, subId)",
                    [parent["id"], sub["id"]],
                )
                page.wait_for_timeout(120)
                state = page.locator(f"#{sub['id']}").evaluate(
                    "el => ({text: (el.innerText || '').trim().length, html: el.innerHTML.length, loadError: (el.innerText || '').includes('加载失败')})"
                )
                results.append({"parent": parent["id"], "subtab": sub["id"], **state})

        page.screenshot(path=str(SCREENSHOT), full_page=True)
        browser.close()

    failed = [item for item in results if item["html"] < 20 or item["loadError"]]
    report = {
        "tabs": len(results),
        "failed": failed,
        "page_errors": page_errors,
        "console_errors": console_errors,
        "screenshot": str(SCREENSHOT),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if failed or page_errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
