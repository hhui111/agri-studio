#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression tests for fast mix direct publishing layout alignment, copywriting modal, and task filter synchronization."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class FastMixPublishUiAndFilterSyncTests(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "web" / "tabs" / "ai_fast_mix.html").read_text(encoding="utf-8")
        self.js = (ROOT / "web" / "static" / "js" / "tabs" / "matrix_publish.js").read_text(encoding="utf-8")
        self.index_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")

    def test_requirement1_layout_alignment_and_copy_modal(self):
        """Requirement 1: Top alignment in grid, fixed heights, and view copywriting implementation."""
        # Top alignment and grid layout
        self.assertIn("align-items:start", self.html)
        self.assertIn("grid-template-columns: 1.15fr 1fr", self.html)
        self.assertIn("height:216px", self.html)

        # Video detail container hidden to avoid vertical offset
        self.assertIn('id="directPubVideoDetails" style="display:none"', self.html)

        # View copywriting button and modal implementation
        self.assertIn('class="btn-direct-pub-copy"', self.js)
        self.assertIn('data-action="view-copy"', self.js)
        self.assertIn("查看文案", self.js)
        self.assertIn("agriDirectPubCopyModal", self.js)
        self.assertIn("showDirectPubVideoDetail", self.js)
        self.assertIn("copyDirectPubText", self.js)
        self.assertIn("closeDirectPubCopyModal", self.js)

    def test_requirement2_filter_and_metric_counts_harmonized(self):
        """Requirement 2: Task status filter dropdown options match summary cards and compound statuses."""
        self.assertIn("function matchesFastMixTaskStatusFilter", self.js)
        self.assertIn("function updateFastMixFilterOptionLabels", self.js)
        self.assertIn("s === '待发布' || s === '发布中'", self.js)
        self.assertIn("s === '已发布' || s === '已手动发布'", self.js)
        self.assertIn("s === '发布失败' || s === '浏览器发布失败'", self.js)

    def test_requirement3_default_filter_is_pending_publish(self):
        """Requirement 3: Default filter should be '待发布' across HTML and JS."""
        self.assertIn('let FAST_MIX_TASK_FILTER = \'待发布\';', self.js)
        self.assertIn('<option value="待发布" selected>待发布</option>', self.html)


if __name__ == "__main__":
    unittest.main()
