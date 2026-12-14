import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        
        print("Navigating to http://127.0.0.1:8899/...")
        await page.goto("http://127.0.0.1:8899/")
        await page.wait_for_timeout(2000)
        
        # 1. 点击劳务预算页签
        print("Clicking '劳务预算' tab...")
        tab_btn = page.locator("button:has-text('劳务预算')").first
        await tab_btn.click()
        await page.wait_for_timeout(2000)
        
        # 2. 检查组价台内容
        print("Checking assembly table content...")
        assembly_rows = await page.locator("#lb-assembly-tbody tr").count()
        print(f"Assembly table rows: {assembly_rows}")
        
        rt_price = await page.locator("#lb-realtime-price").inner_text()
        print(f"Real-time price: {rt_price}")
        
        profit_text = await page.locator("#lb-profit-calc").inner_text()
        print(f"Profit calculation text: {profit_text}")
        
        # 3. 点击组价台第一行的「🔍 明细」展开
        print("Clicking assembly row 1 '🔍 明细'...")
        asmb_detail_btn = page.locator("#lb-assembly-tbody tr button:has-text('🔍 明细')").first
        await asmb_detail_btn.click()
        await page.wait_for_timeout(1000)
        
        # 4. 搜索框搜索 '抹灰 油漆'
        print("Searching '抹灰 油漆'...")
        search_input = page.locator("#lb-search-input")
        await search_input.fill("抹灰 油漆")
        search_btn = page.locator("button:has-text('🔍 四川定额检索')")
        await search_btn.click()
        await page.wait_for_timeout(1500)
        
        # 5. 点击搜索结果中第一项的「🔍 工料机明细」
        print("Clicking search result '🔍 工料机明细'...")
        first_comp_btn = page.locator("#lb-quota-results button:has-text('🔍 工料机明细')").first
        await first_comp_btn.click()
        await page.wait_for_timeout(1500)
        
        # 截图保存到 artifacts
        screenshot_path = "/path/to/home/.gemini/antigravity/brain/b2dc745a-857b-41e9-a021-bf4c59881c13/quota_matching_verified.png"
        await page.screenshot(path=screenshot_path, full_page=True)
        print(f"Saved full page screenshot to: {screenshot_path}")
        
        await browser.close()

if __name__ == '__main__':
    asyncio.run(main())
