#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""api_knowledge 单元与安全回归测试。"""
import os
import sys
from pathlib import Path

# 确保导入当前目录
TEST_DIR = Path(__file__).resolve().parent
PROJECT_DIR = TEST_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import api_knowledge
from agri_studio import app


def assert_true(expr, msg):
    if not expr:
        raise AssertionError(msg)


def test_knowledge_overview():
    res = api_knowledge.get_departments_overview()
    assert_true(isinstance(res, list), "overview 必须是列表")
    assert_true(len(res) == 10, f"必须涵盖 10 个业务部门/模块，实际获得 {len(res)}")
    names = [d["name"] for d in res]
    assert_true("外贸经营管理（Lao W）" in names, "缺少外贸经营管理")
    assert_true("业务统筹（Xiaoyu）" in names, "缺少业务统筹")
    print("PASS: test_knowledge_overview")


def test_knowledge_search():
    hits = api_knowledge.search_knowledge("SOP", dept="xiaoyu", limit=3)
    assert_true(isinstance(hits, list), "检索结果必须是列表")
    assert_true(len(hits) > 0, "小芋部门搜索 SOP 应有命中")
    first = hits[0]
    assert_true("title" in first and "rel_path" in first, "结果缺少 title 或 rel_path")
    assert_true("snippet" in first, "结果缺少正文切片")
    print("PASS: test_knowledge_search")


def test_knowledge_list_files():
    res = api_knowledge.list_dept_files("业务统筹（Xiaoyu）")
    assert_true(res["success"] is True, "列出小芋部门文件应成功")
    entries = res["entries"]
    assert_true(len(entries) > 0, "小芋部门条目不应为空")
    print("PASS: test_knowledge_list_files")


def test_knowledge_read_file_and_traversal_defense():
    # 正常读取
    res = api_knowledge.read_doc_file("业务统筹（Xiaoyu）/README.md")
    assert_true(res["success"] is True, "读取小芋 README 应成功")
    assert_true(res["format"] == "markdown", "README 格式应为 markdown")
    assert_true(len(res["content"]) > 10, "README 内容不应为空")

    # 路径穿越攻击防御
    evil = api_knowledge.read_doc_file("../../../etc/passwd")
    assert_true(evil["success"] is False, "跨根目录穿越必须被拒绝")

    evil2 = api_knowledge.read_doc_file("业务统筹（Xiaoyu）/../../.ssh/id_rsa")
    assert_true(evil2["success"] is False, "相对路径穿越必须被拒绝")
    print("PASS: test_knowledge_read_file_and_traversal_defense")


def test_knowledge_file_endpoint():
    client = app.test_client()
    # 正常请求
    resp = client.get("/knowledge-file/业务统筹（Xiaoyu）/README.md")
    assert_true(resp.status_code == 200, f"正常文件访问应返回 200，实际 {resp.status_code}")
    assert_true("text/plain" in resp.content_type, "Markdown 文件应以 text/plain 响应")

    # 恶意穿越请求
    resp_evil = client.get("/knowledge-file/../../../etc/passwd")
    assert_true(resp_evil.status_code in (400, 404), f"穿越请求必须被拒绝，实际 {resp_evil.status_code}")
    print("PASS: test_knowledge_file_endpoint")


def main():
    test_knowledge_overview()
    test_knowledge_search()
    test_knowledge_list_files()
    test_knowledge_read_file_and_traversal_defense()
    test_knowledge_file_endpoint()
    print("🎉 ALL api_knowledge regression tests passed!")


if __name__ == "__main__":
    main()
