#!/usr/bin/env python3
import tempfile
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import api_ai_media_generation as media


class FakeResponse:
    status_code = 200
    text = ""

    def json(self):
        return {"data": [{"url": "https://example.invalid/generated.png"}]}


def test_score_70_without_issues_passes_without_paid_retry():
    with tempfile.TemporaryDirectory() as td:
        image_path = Path(td) / "generated.png"
        image_path.write_bytes(b"fake")
        with mock.patch.object(media.requests, "post", return_value=FakeResponse()) as post, \
             mock.patch.object(media, "_download", return_value=image_path), \
             mock.patch.object(media, "_audit_ai_image", return_value={
                 "passed": False, "score": 70, "issues": [], "safety_issues": []
             }), \
             mock.patch.object(media, "_register", return_value={"path": str(image_path)}), \
             mock.patch.object(media, "_log_media_cost") as log_cost:
            result = media.generate_image("农业场景", max_retries=0)

    assert result["success"] is True
    assert result["audit"]["forced_pass_reason"] == "score_70_no_concrete_issues"
    assert post.call_count == 1
    log_cost.assert_called_once_with("doubao-seedream", "image_generate")


def test_real_issue_does_not_retry_when_daily_guard_is_zero():
    with tempfile.TemporaryDirectory() as td:
        image_path = Path(td) / "generated.png"
        image_path.write_bytes(b"fake")
        with mock.patch.object(media.requests, "post", return_value=FakeResponse()) as post, \
             mock.patch.object(media, "_download", return_value=image_path), \
             mock.patch.object(media, "_audit_ai_image", return_value={
                 "passed": False, "score": 55, "issues": ["文字泄露"], "safety_issues": []
             }), \
             mock.patch.object(media, "_register", return_value={"path": str(image_path)}), \
             mock.patch.object(media, "_log_media_cost"):
            result = media.generate_image("农业场景", max_retries=0)

    assert result["success"] is False
    assert "已达最大重试" in result["error"]
    assert post.call_count == 1


def test_daily_orchestration_forces_zero_paid_media_retries():
    source = (ROOT / "api_daily_ops.py").read_text(encoding="utf-8")
    assert source.count("max_retries=0") >= 2


def test_visual_audit_usage_is_written_to_cost_ledger():
    with mock.patch("audit.cost.log_cost") as log_cost:
        media._log_model_usage(
            "doubao-pro",
            {"prompt_tokens": 1234, "completion_tokens": 88, "total_tokens": 1322},
            "visual_audit",
        )
    log_cost.assert_called_once_with(
        "doubao-pro",
        tokens_in=1234,
        tokens_out=88,
        task_type="visual_audit",
    )


if __name__ == "__main__":
    test_score_70_without_issues_passes_without_paid_retry()
    test_real_issue_does_not_retry_when_daily_guard_is_zero()
    test_daily_orchestration_forces_zero_paid_media_retries()
    test_visual_audit_usage_is_written_to_cost_ledger()
    print("OK: daily ops AI media token guard")
