#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""飞书知识库 P0 安全与稳定回归测试。"""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import api_feishu
import api_research_engine


def assert_true(expr, msg):
    if not expr:
        raise AssertionError(msg)


def test_read_local_report_only_allows_knowledgebase_markdown():
    kb_dir = Path.home() / ".openclaw" / "workspace" / "knowledgebase"
    kb_dir.mkdir(parents=True, exist_ok=True)
    good = kb_dir / "p0_test_allowed.md"
    good.write_text("# allowed", encoding="utf-8")
    try:
        ok = api_feishu.read_local_report_result(str(good))
        assert_true(ok["success"] is True and ok["content"] == "# allowed", "合法 knowledgebase md 应可读")

        outside = Path(tempfile.gettempdir()) / "p0_forbidden.md"
        outside.write_text("secret", encoding="utf-8")
        denied = api_feishu.read_local_report_result(str(outside))
        assert_true(denied["success"] is False, "knowledgebase 外文件必须拒绝")
        assert_true(denied["code"] == "LOCAL_REPORT_PATH_DENIED", "拒绝原因必须结构化")

        missing = api_feishu.read_local_report_result(str(kb_dir / "missing_p0.md"))
        assert_true(missing["success"] is False and missing["code"] == "LOCAL_REPORT_NOT_FOUND", "缺文件不能 success=true")

        non_md = kb_dir / "p0_test.txt"
        non_md.write_text("txt", encoding="utf-8")
        denied_ext = api_feishu.read_local_report_result(str(non_md))
        assert_true(denied_ext["success"] is False and denied_ext["code"] == "LOCAL_REPORT_TYPE_DENIED", "非 md 必须拒绝")
    finally:
        for p in [good, kb_dir / "p0_test.txt"]:
            try:
                p.unlink()
            except FileNotFoundError:
                pass


def test_feishu_api_wrappers_return_structured_errors_not_exceptions():
    class BoomClient:
        def list_wiki_nodes(self, *args, **kwargs):
            raise RuntimeError("boom-token")
        def get_docx_raw_content(self, *args, **kwargs):
            raise RuntimeError("boom-doc")

    with patch("api_feishu.get_feishu_client", return_value=BoomClient()):
        listed = api_feishu.list_nodes_result("bad")
        assert_true(listed["success"] is False, "list_nodes_result 必须吞异常并返回结构化错误")
        assert_true(listed["code"] == "FEISHU_WIKI_LIST_FAILED", "list 错误码不正确")
        assert_true(listed["nodes"] == [], "失败时 nodes 必须为空数组")

        got = api_feishu.get_node_content_result("bad")
        assert_true(got["success"] is False, "get_node_content_result 必须吞异常并返回结构化错误")
        assert_true(got["code"] == "FEISHU_DOC_READ_FAILED", "get 错误码不正确")


def test_research_search_has_no_hardcoded_fallback_or_mock_results():
    with patch.dict(os.environ, {"TAVILY_API_KEY": "", "SERPER_API_KEY": ""}, clear=False):
        results = api_research_engine.web_search("四川农业政策")
        assert_true(results == [], "无真实搜索 key 时必须返回空数组，禁止 mock 文献伪装真实来源")

    source = Path(api_research_engine.__file__).read_text(encoding="utf-8")
    forbidden_fragments = ["tvly-dev-", "3343afd", "mock_policy.html", "webhook/send?token="]
    for frag in forbidden_fragments:
        assert_true(frag not in source, f"源码不得残留硬编码敏感/Mock片段: {frag}")


def main():
    test_read_local_report_only_allows_knowledgebase_markdown()
    test_feishu_api_wrappers_return_structured_errors_not_exceptions()
    test_research_search_has_no_hardcoded_fallback_or_mock_results()
    print("OK: knowledge base P0 security regressions passed")


if __name__ == "__main__":
    main()
