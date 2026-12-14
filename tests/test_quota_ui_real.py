import asyncio
from playwright.async_api import async_playwright
import os

async def main():
    async with async_playwright() as p:
        chrome_path = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        browser = await p.chromium.launch(executable_path=chrome_path, headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        
        print("1. 正在访问 http://127.0.0.1:8899/ ...")
        await page.goto("http://127.0.0.1:8899/", wait_until="networkidle")
        await asyncio.sleep(2)
        
        print("2. 正在点击 [劳务预算] 顶部页签...")
        tab_btn = await page.wait_for_selector("button.tab-btn[data-tab='labor-budget-manager']", timeout=5000)
        await tab_btn.click()
        await asyncio.sleep(2)
        
        print("3. 正在检查输入框与查询空格多词 [抹灰 油漆]...")
        search_input = await page.wait_for_selector("#lb-search-input", timeout=5000)
        await search_input.fill("抹灰 油漆")
        
        # Click search button
        search_btn = await page.wait_for_selector("button:has-text('查询定额')", timeout=5000)
        await search_btn.click()
        
        # Wait for results
        print("4. 等待定额查询结果返回...")
        await asyncio.sleep(2)
        
        results_html = await page.inner_html("#lb-quota-results")
        
        # Assertions
        assert "模拟数据" not in results_html, "错误: 依然包含模拟数据!"
        assert "14" in results_html, "未找到匹配到的14条结果"
        assert "AP0274" in results_html or "HL0220" in results_html, "未找到期望的定额编号 AP0274/HL0220"
        print("✅ 验证通过: 空格多词【抹灰 油漆】成功检索出14条真实定额数据!")
        
        # Check container height and overflow
        box = await page.locator("#lb-quota-results").bounding_box()
        print(f"Container height: {box['height']}px")
        assert box['height'] <= 300, f"容器高度过大: {box['height']}px"
        overflow_y = await page.eval_on_selector("#lb-quota-results", "el => window.getComputedStyle(el).overflowY")
        print(f"Container overflow-y: {overflow_y}")
        assert overflow_y == "auto" or overflow_y == "scroll", f"overflow-y 不是 auto/scroll: {overflow_y}"
        print("✅ 验证通过: 定额搜索结果容器已限制为约2条高度，其余在容器内滚动!")
        
        screenshot_path = "/path/to/home/csMVP/agri_studio/tests/labor_budget_real_quota.png"
        await page.screenshot(path=screenshot_path)
        print(f"6. 截图保存至: {screenshot_path}")
        
        await browser.close()
        print("=== 全部自动化端到端测试 PASS! ===")

if __name__ == "__main__":
    asyncio.run(main())
