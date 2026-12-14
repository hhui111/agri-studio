import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        
        await page.goto("http://127.0.0.1:8899/")
        await page.wait_for_timeout(2000)
        
        # 点击劳务预算页签
        tab_btn = page.locator("button:has-text('劳务预算')").first
        await tab_btn.click()
        await page.wait_for_timeout(1500)
        
        # 此时位于「造价数据基座」页签
        # 截图 1：全宽的基座库（未搜索前）
        screenshot_empty = "/path/to/home/.gemini/antigravity/brain/b2dc745a-857b-41e9-a021-bf4c59881c13/fullwidth_base_pane.png"
        await page.screenshot(path=screenshot_empty)
        print(f"Saved empty base pane screenshot to: {screenshot_empty}")
        
        # 搜索 '抹灰 油漆'
        search_input = page.locator("#lb-search-input")
        await search_input.fill("抹灰 油漆")
        search_btn = page.locator("button:has-text('查询定额')").first
        await search_btn.click()
        await page.wait_for_timeout(1500)
        
        # 点击第一项的「🔍 工料机明细」
        comp_btn = page.locator("#lb-quota-results button:has-text('🔍 工料机明细')").first
        await comp_btn.click()
        await page.wait_for_timeout(1500)
        
        # 截图 2：全宽的基座库及全量工料机明细展开
        screenshot_expanded = "/path/to/home/.gemini/antigravity/brain/b2dc745a-857b-41e9-a021-bf4c59881c13/fullwidth_base_expanded.png"
        await page.screenshot(path=screenshot_expanded, full_page=True)
        print(f"Saved expanded base pane screenshot to: {screenshot_expanded}")
        
        await browser.close()
        print("Test finished successfully!")

if __name__ == '__main__':
    asyncio.run(main())
