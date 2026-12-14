import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 1100})
        
        await page.goto("http://127.0.0.1:8899/")
        await page.wait_for_timeout(1500)
        
        tab_btn = page.locator("button:has-text('劳务预算')").first
        await tab_btn.click()
        await page.wait_for_timeout(1500)
        
        bid_subtab = page.locator("button:has-text('标前测算与组价')").first
        await bid_subtab.click()
        await page.wait_for_timeout(1000)
        
        asmb_detail_btn = page.locator("#lb-assembly-tbody tr button:has-text('🔍 明细')").first
        await asmb_detail_btn.click()
        await page.wait_for_timeout(1000)
        
        # 滚动并截图组价台内嵌工料机明细表
        screenshot_full = "/path/to/home/.gemini/antigravity/brain/b2dc745a-857b-41e9-a021-bf4c59881c13/quota_resources_table_view.png"
        detail_div = page.locator("#lb-asmb-detail-8")
        if await detail_div.count() > 0:
            await detail_div.scroll_into_view_if_needed()
            await page.wait_for_timeout(500)
        await page.screenshot(path=screenshot_full)
        print(f"Saved detail view to: {screenshot_full}")
        
        await browser.close()

if __name__ == '__main__':
    asyncio.run(main())
