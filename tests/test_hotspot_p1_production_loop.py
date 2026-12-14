#!/usr/bin/env python3
"""P1 production-loop regressions for hotspot tab."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGRI = ROOT / "agri_studio.py"
HOTSPOT_JS = ROOT / "web/static/js/tabs/hotspot.js"
AI_MEDIA = ROOT / "api_ai_media_generation.py"


def read(path):
    return path.read_text(encoding="utf-8")


def test_backend_exposes_real_ai_topic_generation_endpoint():
    src = read(AGRI)
    assert "@app.route('/api/hotspot/generate_topics'" in src
    assert "def generate_hotspot_topics" in src
    assert "hotspot_title" in src
    assert "hook" in src
    assert "script_outline" in src
    assert "conversion_path" in src


def test_backend_exposes_hotspot_analyze_endpoint_for_buttons():
    src = read(AGRI)
    assert "@app.route('/api/hotspot/analyze'" in src
    assert "def analyze_hotspot_source" in src
    assert "hook_analysis" in src
    assert "same_style_topics" in src
    assert "short_script" in src


def test_ai_video_generation_has_async_job_api_not_blocking_wait_true():
    src = read(AGRI)
    assert "AI_VIDEO_JOBS" in src
    assert "@app.route('/api/hotspot/ai_video_job'" in src
    assert "@app.route('/api/hotspot/ai_video_status'" in src
    assert "wait=False" in src
    js = read(HOTSPOT_JS)
    assert "generateAiVideoJob" in js
    assert "pollAiVideoJob" in js
    assert "generate_ai_video" not in js[js.index("async function generateAiMedia") : js.index("function renderAiMediaResult")]


def test_frontend_ai_topic_and_analysis_use_real_backend_not_placeholder():
    js = read(HOTSPOT_JS)
    assert "AI分析功能开发中" not in js
    assert "/generate_topics" in js
    assert "/analyze" in js
    assert "生成选题失败" in js
    assert "renderHotspotAnalysisResult" in js


def test_ai_media_module_supports_nonblocking_video_creation():
    src = read(AI_MEDIA)
    assert "def generate_video" in src
    assert "wait: bool = True" in src
    assert "if not wait:" in src


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("OK: hotspot P1 production loop regressions passed")
