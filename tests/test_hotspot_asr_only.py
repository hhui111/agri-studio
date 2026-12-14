#!/usr/bin/env python3
"""Regression checks for hotspot ASR-only filtering.

These tests intentionally hit the running local Flask service because the dashboard
loads hotspot data through HTTP endpoints in production.
"""

import json
import http.cookiejar
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8899"
SCRAPED = Path.home() / "csMVP/douyin/scraped_videos.jsonl"


def fetch_json(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def has_real_asr_text(value):
    return isinstance(value, str) and bool(value.strip())


def score_hotspot_asr_quality(asr_text, status="", source_type=""):
    text = str(asr_text or "").strip()
    if not text:
        return 0.0, False
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    ascii_alpha = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    useful = cjk + ascii_alpha
    cjk_ratio = cjk / max(1, useful)
    score = 1.0
    if len(text) < 12:
        score -= 0.35
    if cjk_ratio < 0.45:
        score -= 0.55
    if "low" in str(status or "").lower() or "fallback" in str(source_type or "").lower():
        score -= 0.25
    score = max(0.0, min(1.0, round(score, 2)))
    return score, score >= 0.55 and cjk_ratio >= 0.45


def expected_douyin_asr_count():
    count = 0
    with SCRAPED.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if not line.strip():
                continue
            item = json.loads(line)
            aweme_id = str(item.get("aweme_id", ""))
            _, usable = score_hotspot_asr_quality(item.get("asr_text"), item.get("asr_status"), item.get("asr_source_type"))
            if len(aweme_id) == 19 and aweme_id.isdigit() and has_real_asr_text(item.get("asr_text")) and usable:
                count += 1
    return count


def test_hotspot_list_contains_only_items_with_real_asr():
    rows = fetch_json("/api/hotspot/list")
    assert rows, "hotspot list should expose existing ASR-backed videos"
    assert all(has_real_asr_text(row.get("asr_text")) for row in rows)


def test_hotspot_status_douyin_counts_only_asr_backed_videos():
    status = fetch_json("/api/hotspot/status")
    assert status["douyin"] == expected_douyin_asr_count()


def test_hotspot_collect_douyin_counts_only_asr_backed_videos():
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    token_req = urllib.request.Request(BASE + "/api/write_token", headers={"Origin": BASE})
    with opener.open(token_req, timeout=10) as response:
        token = json.loads(response.read().decode("utf-8"))["token"]
    req = urllib.request.Request(
        BASE + "/api/hotspot/collect",
        data=json.dumps({"type": "douyin", "_token": token}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Origin": BASE, "X-Agri-Studio-Token": token},
        method="POST",
    )
    with opener.open(req, timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8"))
    assert payload["count"] == expected_douyin_asr_count()
