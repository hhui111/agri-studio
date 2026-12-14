#!/usr/bin/env python3
"""P0 regressions for hotspot data trust and upload security."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGRI = ROOT / "agri_studio.py"
HOTSPOT_JS = ROOT / "web/static/js/tabs/hotspot.js"


def read(path):
    return path.read_text(encoding="utf-8")


def test_wechat_hotspot_metrics_do_not_use_random_fabrication():
    src = read(AGRI)
    hotspot_region = src[src.index("@app.route('/api/hotspot/list'"):src.index("# Sort by the latest successful collection")]
    assert "random.randint" not in hotspot_region
    assert 'metric_confidence' in hotspot_region
    assert 'metrics_missing' in hotspot_region


def test_collect_douyin_uses_same_asr_quality_gate_as_status_and_list():
    src = read(AGRI)
    collect_region = src[src.index("def collect_hotspot_real") : src.index("# =====================================================================", src.index("def collect_hotspot_real"))]
    assert "normalize_hotspot_asr_meta" in collect_region
    assert "usable_for_ai" in collect_region
    assert "has_real_asr_text" in collect_region


def test_hotspot_asr_quality_score_and_reject_reason_are_exposed():
    src = read(AGRI)
    assert "def score_hotspot_asr_quality" in src
    assert "asr_quality_score" in src
    assert "usable_for_ai" in src
    assert "asr_reject_reason" in src


def test_uploaded_video_endpoint_enforces_size_type_and_duration_limits():
    src = read(AGRI)
    upload_region = src[src.index("def analyze_uploaded_video") : src.index("# =============================================================================", src.index("def analyze_uploaded_video") + 1)]
    assert "MAX_HOTSPOT_UPLOAD_BYTES" in src
    assert "ALLOWED_HOTSPOT_VIDEO_EXTENSIONS" in src
    assert "content_length" in upload_region or "request.content_length" in upload_region
    assert "mimetype" in upload_region
    assert "MAX_HOTSPOT_VIDEO_DURATION_SECONDS" in src
    assert "get_video_info" in upload_region


def test_ai_media_config_does_not_expose_internal_paths_or_key_tail():
    src = (ROOT / "api_ai_media_generation.py").read_text(encoding="utf-8")
    config_region = src[src.index("def config_status") :]
    assert '"has_api_key"' in config_region
    assert '"api_key_tail"' not in config_region
    assert '"output_root"' not in config_region
    assert '"openai_base_url"' not in config_region
    assert '"anthropic_base_url"' not in config_region


def test_hotspot_frontend_removes_simulated_success_and_escapes_llm_fields():
    js = read(HOTSPOT_JS)
    assert "模拟采集完成" not in js
    assert "if (!res.ok || data.success === false)" in js
    assert "console.log(text)" not in js
    assert "escapeHtml(b.filming_method" in js
    assert "escapeHtml(b.content_direction" in js
    assert "escapeHtml(b.operator_analysis" in js


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("OK: hotspot P0 trust/security regressions passed")
