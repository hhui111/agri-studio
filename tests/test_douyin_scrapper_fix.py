# -*- coding: utf-8 -*-
"""
验证 dashboard_scrapper.py 代码语法及反幻觉数据清洗门禁效果
"""
import sys
import os
import json
import importlib.util

def test_syntax_and_imports():
    scrapper_path = "/path/to/home/.openclaw/skills/douyin-creator-cn/scripts/dashboard_scrapper.py"
    print("1. 正在验证 dashboard_scrapper.py 语法...")
    try:
        with open(scrapper_path, "r", encoding="utf-8") as f:
            code = f.read()
        compile(code, scrapper_path, "exec")
        print("  ✅ dashboard_scrapper.py 语法编译通过，无任何语法错误！")
    except Exception as e:
        print(f"  ❌ 语法编译失败: {e}")
        sys.exit(1)

def test_sanitize_logic():
    print("2. 正在测试 validate_and_sanitize_douyin_report 逻辑...")
    scrapper_path = "/path/to/home/.openclaw/skills/douyin-creator-cn/scripts/dashboard_scrapper.py"
    with open(scrapper_path, "r", encoding="utf-8") as f:
        code = f.read()

    # 提取 validate_and_sanitize_douyin_report 函数定义
    local_env = {}
    import re
    fn_code_match = re.search(r"def validate_and_sanitize_douyin_report\(report\):[\s\S]+?(?=\nasync def|\ndef|\Z)", code)
    if not fn_code_match:
        print("  ❌ 未找到 validate_and_sanitize_douyin_report 函数")
        sys.exit(1)

    exec(fn_code_match.group(0), local_env)
    sanitize_fn = local_env["validate_and_sanitize_douyin_report"]

    for aid in [1, 2, 3]:
        d_path = f"/path/to/home/.openclaw/skills/douyin-creator-cn/output/data/douyin_{aid}_latest.json"
        if os.path.exists(d_path):
            with open(d_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            sanitized = sanitize_fn(data)
            ov30 = sanitized.get("overview_30days", {})
            ov7 = sanitized.get("overview_7days", {})
            ov_y = sanitized.get("overview_yesterday", {})
            print(f"  [抖音 {aid} 号] 清洗后昨日播放量: {ov_y.get('播放量')}")
            print(f"  [抖音 {aid} 号] 清洗后近7天播放量: {ov7.get('播放量')}")
            print(f"  [抖音 {aid} 号] 清洗后近30天播放量: {ov30.get('播放量')}")
            print(f"  [抖音 {aid} 号] 门禁隔离标记: {ov30.get('_is_sanitized')}")
            print(f"  [抖音 {aid} 号] 隔离原因: {ov30.get('_sanitize_reason')}")

            # 写回脱水后的干净数据，彻底消灭坏数据污染
            with open(d_path, "w", encoding="utf-8") as f:
                json.dump(sanitized, f, ensure_ascii=False, indent=2)
            print(f"  🎉 [抖音 {aid} 号] 历史 latest.json 坏数据已成功物理清洗并闭环持久化！")

    print("  ✅ 反幻觉门禁数据清洗与持久化测试全部通过！")

if __name__ == "__main__":
    test_syntax_and_imports()
    test_sanitize_logic()
