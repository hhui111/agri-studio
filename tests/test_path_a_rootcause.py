"""路径A合成/发布根因修复的回归测试。全程用临时文件和本地页面，不写线上台账、不连平台。"""
import asyncio
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent)]

import api_browser_publish  # noqa: E402
import publish_draft  # noqa: E402
import real_shot_dedup  # noqa: E402
import real_shot_promo_engine as engine  # noqa: E402


def _status_with(tmp_path, started_at, alive=False, scanned=()):
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"status": "running", "ylh_id": "YLHTD1", "progress": 50, "started_at": started_at,
                                 "specs": [{}, {}, {}, {}], "results": []}), "utf-8")
    with patch.object(engine, "PROMO_STATE_FILE", state), \
         patch.object(engine, "_scan_completed_promo_results", return_value=list(scanned)), \
         patch.object(engine, "_promo_worker_alive", return_value=alive):
        return engine.get_real_shot_promo_status()


def test_dead_worker_is_reported_instead_of_running_forever(tmp_path):
    old = (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
    st = _status_with(tmp_path, old, scanned=[{"a": 1}])
    assert st["status"] == "failed"
    assert "已完成 1/4" in st["message"]


def test_live_worker_and_startup_window_stay_running(tmp_path):
    old = (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
    assert _status_with(tmp_path, old, alive=True)["status"] == "running"
    assert _status_with(tmp_path, datetime.now().isoformat(timespec="seconds"))["status"] == "running"


def test_all_videos_present_still_completes_after_restart(tmp_path):
    old = (datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds")
    assert _status_with(tmp_path, old, scanned=[{}, {}, {}, {}])["status"] == "completed"


@pytest.mark.parametrize("out,err,expect", [
    ("❌ 发布脚本异常: LoginPending('x')", "", "扫码"),
    ("", '<div class="buttons-BoCvr4">…</div> subtree intercepts pointer events', "buttons-BoCvr4"),
    ("❌ 发布脚本异常: RuntimeError('「发布时间」点击失败：被遮挡（buttons 我知道了）')", "", "「发布时间」点击失败"),
    ("普通输出", "", ""),
])
def test_failure_reason_is_specific(out, err, expect):
    reason = api_browser_publish._explain_publish_failure(out, err)
    assert expect in reason if expect else reason == ""


def test_cover_never_crosses_batch_or_uses_generic(tmp_path):
    video_r2 = tmp_path / "YLHTD1_抖音推广02_算账_R02.mp4"
    video_old = tmp_path / "YLHTD1_抖音推广02_算账.mp4"
    (tmp_path / "YLHTD1_抖音推广02_封面.jpg").write_bytes(b"x")
    assert publish_draft.resolve_cover_path(str(video_old)).name == "YLHTD1_抖音推广02_封面.jpg"
    (tmp_path / "cover.jpg").write_bytes(b"x")
    (tmp_path / "别的资源_推广02_封面.jpg").write_bytes(b"x")
    with patch.object(publish_draft, "MATRIX_COVER_DIR", tmp_path / "none"):
        assert publish_draft.resolve_cover_path(str(video_r2)) is None
    (tmp_path / "YLHTD1_抖音推广02_封面_R02.jpg").write_bytes(b"x")
    assert publish_draft.resolve_cover_path(str(video_r2)).name == "YLHTD1_抖音推广02_封面_R02.jpg"


def test_generation_uses_publish_gate_title_rule(tmp_path):
    log = tmp_path / "records.jsonl"
    log.write_text(json.dumps({"success": True, "platform": "douyin", "slot": "1", "ts": "2026-11-03 22:34:09",
                               "title": "南充·仪陇246亩盛产桑园！带3座2000平蚕棚·丝厂保底包收", "video_path": "/x/a.mp4"},
                              ensure_ascii=False) + "\n", "utf-8")
    with patch.object(api_browser_publish, "BROWSER_PUBLISH_LOG", log):
        with pytest.raises(real_shot_dedup.DedupError) as err:
            engine._check_titles_against_publish_gate([{"title": "南充仪陇246亩盛产桑园转让！带三座蚕棚丝厂保底包收"}])
        assert err.value.conflicts[0]["video"] == 1
        engine._check_titles_against_publish_gate([{"title": "天气晴好适合下地种些什么新品种蔬菜呢"}])


def test_append_record_refuses_test_rows(tmp_path):
    log = tmp_path / "records.jsonl"
    with patch.object(api_browser_publish, "BROWSER_PUBLISH_LOG", log):
        api_browser_publish._append_record({"title": "真实标题"})
    assert not log.exists()


PAGE = """<!doctype html><body style="margin:0">
<input id="title" placeholder="作品标题" style="position:absolute;top:20px;left:20px;width:300px;height:40px">
<div id="cover" style="position:absolute;top:100px;left:20px;width:120px;height:60px">%s</div>
<div id="guide" style="position:fixed;inset:0;background:rgba(0,0,0,.3);z-index:9">
  <div class="buttons-BoCvr4" style="position:absolute;inset:0"><button id="ok" style="position:absolute;top:300px;left:20px">我知道了</button></div>
</div>
<div id="modal" class="semi-modal" style="display:none;position:fixed;inset:80px;background:#fff;z-index:5">
  <span id="tab">上传封面</span><input id="f" type="file" accept="image/*" style="display:none">
  <button id="done" %s>完成</button>
</div>
<script>
ok.onclick = () => guide.remove();
cover.onclick = () => modal.style.display = 'block';
done.onclick = () => { if (f.files.length) { window.uploaded = f.files[0].name; modal.style.display = 'none'; } };
</script></body>"""


async def _with_page(html, fn):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.set_content(html)
        try:
            return await fn(page)
        finally:
            await browser.close()


def test_guide_popup_no_longer_blocks_clicks():
    async def run(page):
        await publish_draft.safe_click(page, page.locator("#title"), "作品标题", timeout=1500)
        return await page.locator("#guide").count()
    assert asyncio.run(_with_page(PAGE % ("选择封面", ""), run)) == 0


def test_unknown_blocker_names_the_step():
    html = """<body><input id="t" style="position:absolute;top:10px"><div class="cover-blocker"
      style="position:fixed;inset:0;z-index:9">系统提示</div></body>"""
    async def run(page):
        with pytest.raises(RuntimeError, match="「发布时间」点击失败：被遮挡.*cover-blocker"):
            await publish_draft.safe_click(page, page.locator("#t"), "发布时间", timeout=500, attempts=1)
    asyncio.run(_with_page(html, run))


def test_cover_applied_only_when_uploaded_and_saved(tmp_path):
    cover = tmp_path / "封面.jpg"
    cover.write_bytes(b"x")
    async def run(page):
        result = await publish_draft.apply_douyin_cover(page, cover)
        return result, await page.evaluate("window.uploaded")
    (ok, note), uploaded = asyncio.run(_with_page(PAGE % ("竖封面3:4", ""), run))
    assert ok and note == "封面.jpg" and uploaded == "封面.jpg"


def test_cover_reports_failure_when_entry_missing_or_modal_stuck(tmp_path):
    cover = tmp_path / "封面.jpg"
    cover.write_bytes(b"x")
    ok, note = asyncio.run(_with_page(PAGE % ("别的内容", ""), lambda page: publish_draft.apply_douyin_cover(page, cover)))
    assert not ok and "没有打开封面弹窗" in note
    stuck = PAGE.replace("modal.style.display = 'none'; }", "}") % ("选择封面", "")
    ok, note = asyncio.run(_with_page(stuck, lambda page: publish_draft.apply_douyin_cover(page, cover)))
    assert not ok and "未确认保存" in note
