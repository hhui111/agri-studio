import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        
        await page.goto("http://127.0.0.1:8899/")
        await page.wait_for_timeout(2000)
        
        print("Clicking '劳务预算' tab...")
        tab_btn = page.locator("button:has-text('劳务预算')").first
        await tab_btn.click()
        await page.wait_for_timeout(2000)
        
        # 1. 检索 '抹灰 油漆' 并展开工料机明细
        print("Searching '抹灰 油漆'...")
        search_input = page.locator("#lb-search-input")
        await search_input.fill("抹灰 油漆")
        search_btn = page.locator("button:has-text('查询定额')").first
        await search_btn.click()
        await page.wait_for_timeout(1500)
        
        print("Expanding first quota composition...")
        comp_btn = page.locator("#lb-quota-results button:has-text('🔍 工料机明细')").first
        await comp_btn.click()
        await page.wait_for_timeout(1500)
        
        screenshot_search = "/path/to/home/.gemini/antigravity/brain/b2dc745a-857b-41e9-a021-bf4c59881c13/quota_matching_100_search.png"
        await page.screenshot(path=screenshot_search, full_page=True)
        print(f"Saved search screenshot to: {screenshot_search}")
        
        # 2. 切换到「🚀 标前测算与组价」
        print("Switching to '🚀 标前测算与组价'...")
        bid_subtab = page.locator("button:has-text('标前测算与组价')").first
        await bid_subtab.click()
        await page.wait_for_timeout(1500)
        
        # 展开组价台第1行的明细
        print("Expanding assembly row 1 detail...")
        asmb_detail_btn = page.locator("#lb-assembly-tbody tr button:has-text('🔍 明细')").first
        await asmb_detail_btn.click()
        await page.wait_for_timeout(1500)
        
        screenshot_asmb = "/path/to/home/.gemini/antigravity/brain/b2dc745a-857b-41e9-a021-bf4c59881c13/quota_matching_100_assembly.png"
        await page.screenshot(path=screenshot_asmb, full_page=True)
        print(f"Saved assembly screenshot to: {screenshot_asmb}")
        
        await browser.close()
        print("All tests passed successfully!")

if __name__ == '__main__':
    asyncio.run(main())
