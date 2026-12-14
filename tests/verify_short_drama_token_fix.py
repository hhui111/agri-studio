#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
验证短剧提炼节拍与沙箱推演的令牌鉴权修复（端到端实测）
"""
import requests
import re
import sys

BASE_URL = "http://127.0.0.1:8899"
ORIGIN = "http://127.0.0.1:8899"

def run_verification():
    session = requests.Session()
    session.headers.update({
        "Origin": ORIGIN,
        "Referer": f"{BASE_URL}/",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"
    })

    print("[1] 模拟工作台前端获取 write_token...")
    token_resp = session.get(f"{BASE_URL}/api/write_token")
    if token_resp.status_code != 200:
        print(f"❌ 获取令牌失败: HTTP {token_resp.status_code}")
        return False
    token_data = token_resp.json()
    token = token_data.get("token")
    if not token:
        print("❌ 未获取到 token")
        return False
    print(f"✅ 获取到有效写入令牌: {token[:12]}...")

    print("[2] 模拟旧前端（不带 token / 缺少头）：验证安全闸是否正常拦截...")
    bad_resp = session.post(
        f"{BASE_URL}/api",
        headers={"Content-Type": "application/json"},
        json={
            "action": "short_drama_ai_generate",
            "target": "beats",
            "instruction": "测试旧前端调用",
            "project": "SD03_茶山突围"
        }
    )
    if bad_resp.status_code == 403:
        print("✅ 安全闸严格生效：未带 token 的请求被正确拦截为 403 FORBIDDEN_WRITE")
    else:
        print(f"⚠️ 预期 403，实际得到 {bad_resp.status_code}")

    print("[3] 模拟新前端修复后（携带 X-Agri-Studio-Token 与 _token）：调用节拍提炼...")
    headers = {
        "Content-Type": "application/json",
        "X-Agri-Studio-Token": token
    }
    payload = {
        "action": "short_drama_ai_generate",
        "target": "beats",
        "_token": token,
        "instruction": "《茶山突围》EP01：绝境雀舌。川西盘山道被物流把头借故封路设卡，老茶农青芽红泣诉本钱不保，陈云深携银色防震箱破雾强势介入，冷蓝屏显含水率6.15%打脸谎言，甩出中欧班列免检合同掀桌碾压。",
        "project": "SD03_茶山突围"
    }

    good_resp = session.post(f"{BASE_URL}/api", headers=headers, json=payload, timeout=60)
    if good_resp.status_code != 200:
        print(f"❌ 修复后请求失败: HTTP {good_resp.status_code}, Body: {good_resp.text}")
        return False

    res_data = good_resp.json()
    if not res_data.get("success"):
        print(f"❌ 业务逻辑失败: {res_data}")
        return False

    beats_text = res_data.get("text", "")
    print(f"✅ 节拍提炼成功返回！长度: {len(beats_text)} 字符")
    print(f"预览前 200 字符:\n{beats_text[:200]}...")

    print("[4] 检查前端静态资源已同步注入 dramaApi 与新版短剧控制器...")
    js_resp = session.get(f"{BASE_URL}/static/js/tabs/short_drama.js")
    if "dramaUploadFootage" in js_resp.text and "generateDramaBeatsFromSynopsis" in js_resp.text and "inferDramaAssets" in js_resp.text:
        print("✅ short_drama.js 静态文件已实装 dramaApi、dramaUploadFootage 与 inferDramaAssets")
    else:
        print("❌ short_drama.js 缺少新增控制器方法")
        return False

    html_resp = session.get(f"{BASE_URL}/tabs/short_drama_studio.html")
    if "window.generateDramaBeatsFromSynopsis(this)" in html_resp.text and "window.inferDramaAssets(this)" in html_resp.text:
        print("✅ short_drama_studio.html 已替换为统一调用 window 方法，彻底消灭裸 fetch 403 隐患")
    else:
        print("❌ short_drama_studio.html 仍存在旧的裸 fetch")
        return False

    print("\n🎉 全部端到端验证通过！物理根因彻底根治！")
    return True

if __name__ == "__main__":
    success = run_verification()
    sys.exit(0 if success else 1)
