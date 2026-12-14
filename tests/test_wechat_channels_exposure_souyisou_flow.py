#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression checks for WeChat Channels exposure automation search flow.

Locks Hui Ge's required runtime logic:
1. Activate/open WeChat Mac desktop client.
2. Click left sidebar 搜一搜.
3. Search with the same keyword source as Douyin exposure automation.
4. For every keyword: click the 视频 tab in the first tab row under the top search box,
   then click 最新/最热 in the next row under the video tab via VLM-located dynamic coordinates.
5. Process 5-10 videos per keyword in result order.
6. For each video: extract ASR/metadata, like/collect/comment, close video, return to results.
7. For later keywords: re-click 视频/最新/最热 tabs after the new search result page loads.
"""
import importlib.util
import asyncio
from pathlib import Path

ROOT = Path('/path/to/home/csMVP/wechat_channels')
BOT = ROOT / 'wechat_channels_embodied.py'
SCHEDULER = ROOT / 'wechat_channels_scheduler.py'
WEB = Path('/path/to/home/.openclaw/skills/find-agri-info-workflow/scripts/web/tabs/exposure.html')


def _read(path: Path) -> str:
    return path.read_text(encoding='utf-8')


def _assert(condition, message):
    if not condition:
        raise AssertionError(message)


def test_bot_uses_douyin_keyword_source_and_souyisou_flow():
    src = _read(BOT)
    _assert('from douyin.douyin_agri_bot import' in src, 'must import Douyin exposure keyword/decision helpers')
    _assert('get_agri_search_keyword' in src, 'must use the same keyword source as Douyin exposure automation')
    _assert('def choose_wechat_keywords' in src, 'must centralize WeChat keyword selection')
    _assert('activate_wechat_front(driver' in src or 'driver.activate_app("WeChat")' in src, 'must open/activate WeChat Mac desktop client')
    _assert('click_wechat_souyisou' in src, 'must click left sidebar 搜一搜 icon')
    _assert('fixed_souyisou_tab_point' in src, 'must use current calibrated left-bar 搜一搜 coordinate')
    _assert('scan_souyisou_sidebar_candidates' in src, 'must verify left-bar candidates when VLM cannot identify 搜一搜')
    _assert('WECHAT_SOUYISOU_ENTRY_BBOX_PATH' in src, 'must persist and load the user-marked 搜一搜 icon bbox')
    _assert('SOUYISOU_ENTRY_SAFE_RATIO = 0.80' in src, 'must click inside the inner 80% of the marked 搜一搜 bbox')
    _assert('30.0, 636.0' not in src, 'must not use the mistaken lower-sidebar 搜一搜 coordinate')
    _assert('def focus_souyisou_window' in src and '微信 (窗口)' in src, 'must bring 搜一搜 independent window to front after entry click')
    _assert('prefer_souyisou=False' in src and 'focus_souyisou_window(account_id)' in src, 'screenshot/click helpers must support keeping 搜一搜 independent window in front')
    _assert('prefix, account_id=account_id, prefer_souyisou=True' in src, '搜一搜 page-state verification must not reactivate the default chat window before screenshots')
    _assert('搜索输入框-{label_suffix}", radius_x=3, radius_y=3, prefer_souyisou=True' in src, '搜一搜 search input clicks must keep the independent 搜一搜 window in front')
    _assert('verify_search_input_contains_keyword' in src, 'must verify keyword is actually written before clicking search')
    _assert('避免空搜索' in src, 'must stop instead of submitting an empty 搜一搜 search')
    _assert('搜索按钮", radius_x=14, radius_y=6, prefer_souyisou=True' in src, '搜一搜 search button clicks must keep the independent 搜一搜 window in front')
    _assert('视频页签", radius_x=12, radius_y=5, prefer_souyisou=True' in src, '搜一搜 result tab clicks must keep the independent 搜一搜 window in front')
    _assert('视频卡片{label}", radius_x=8, radius_y=6, prefer_souyisou=True' in src, 'video card clicks must keep the independent 搜一搜 window in front')
    _assert('使用微信桌面版骨架 Tab_Search 点击搜一搜' not in src, 'must not use stale Tab_Search DNA coordinate; it clicks wrong icon/avatar')
    _assert('input_souyisou_keyword' in src, 'must input keyword into 搜一搜 search box')
    _assert('fixed_souyisou_search_input_point' in src, 'must bypass screencapture failure with fixed search-box coordinates')
    _assert('fixed_souyisou_search_button_point' in src, 'must click green 搜索 button after entering keyword')
    _assert('locate_wechat_global_network_result_point' in src, 'must locate 微信全局搜索“搜索网络结果” row instead of blind clicking')
    _assert('(win_x + 160, win_y + 62)' not in src, 'must not use stale global-search suggestion coordinate')
    _assert('WECHAT_CHANNELS_CLEAN_STALE_TABS_ON_START' in src, 'startup Cmd+W cleanup must be opt-in')
    _assert('WECHAT_CHANNELS_CLOSE_SOUYISOU_ON_SUCCESS' in src, 'success cleanup must not close 搜一搜 unless explicitly enabled')
    _assert('sys.exit(3)' in src, 'zero-exposure runs must return non-zero so scheduler does not log false success')
    _assert('fixed_result_search_input_point' in src and '搜索结果页顶部输入框路径' in src, 'subsequent keywords must use result-page top search box')
    _assert('prepare_result_page_for_next_keyword' in src, 'after each keyword, bot must return to result page top before searching the next keyword')
    _assert('下一关键词将直接使用顶部搜索框' in src, 'next keyword must be searched from the result-page top search box')
    _assert('previous_keyword_not_ready_for_top_search' in src, 'must stop/record if previous keyword cannot return to result page for top search')
    _assert('ensure_souyisou_search_results' in src, 'must strongly verify 搜一搜 search results before tab/card clicks')
    _assert('souyisou_loading' in src and '继续等待' in src, 'must wait when 搜一搜 icon is selected but content is still loading')
    _assert('左侧搜一搜(直击确认)' not in src, 'must not double-click 搜一搜 entry because second click can close/toggle it')
    _assert('不再重复点击入口或切全局搜索' in src, 'must preserve opened 搜一搜 loading state instead of falling through to fallback clicks')
    _assert('SOUYISOU_CLICK_LOADING' in src, 'loading entry state must be distinguishable from failed entry state')
    _assert('SEARCH_BLOCKED_LOADING' in src and '不重试不切全局搜索' in src, 'loading 搜一搜 must stop the run instead of retrying into chat/global search')
    _assert('WECHAT_CHANNELS_ALLOW_GLOBAL_SEARCH_FALLBACK' in src, 'global search fallback must be opt-in after repeated failures')
    _assert('capture_navigation_debug' in src, 'must save navigation failure screenshots for diagnosis')
    _assert('禁用聊天列表顶部 Search_Box' in src or '禁止再使用聊天列表顶部 Search_Box' in src, 'must target 搜一搜 page center input, not chat-list Search_Box')
    _assert('ensure_video_hot_tabs' in src, 'must click 视频 and 最热/最新 tabs after each keyword search')
    _assert('VLM_HTTP_URL = os.getenv("WECHAT_CHANNELS_VLM_HTTP_URL", "http://127.0.0.1:18990/vision_read_image")' in src, 'VLM HTTP URL must match the actual vision_mcp_fast --http port')
    _assert('视频页签优先在搜索框下第一行用 VLM 识别文字后点击' in src, '视频 tab must be VLM-located by text in the first tab row under the result-page search box')
    _assert('最新/最热在视频页签下一行' in src, '最新/最热 tabs must be treated as the row under the video tab')
    _assert('skeleton_center("Result_Video_Tab", (179, 131))' in src, 'video tab fallback must use current first-row 视频 coordinate, not 文章/听一听')
    _assert('skeleton_center("Result_Video_Tab", (526, 131))' not in src, 'old video fallback x=526 hits the wrong first-row tab')
    _assert('fallback_point=None' in src, 'dynamic 视频/最新/最热 tab clicks must not pass fixed fallback points')
    _assert('fallback_point=fixed_video_sort_tab_point' not in src, 'must not use fixed fallback for 最新/最热')
    _assert('fixed_result_top_video_tab_point' in src and '搜索框下第一行页签骨架兜底' in src, 'fixed video tab point may only be a fallback')
    _assert('未看到下一行最新/最热筛选' in src, 'video tab success must require the next-row latest/hot filter to appear')
    _assert('点击 VLM 识别到的视频页签下一行『{sort_tab_name}』页签' in src, 'sort tabs must use VLM-located positions in the row under the video tab')
    _assert('每次搜索关键词进入搜索结果页面后，都点击“视频”和随机排序筛选页签' in src, 'must select video/sort tabs for every keyword, not only the first keyword')
    _assert('validate_result_tab_detection' in src, 'must validate VLM tab bbox before clicking dynamic tabs')
    _assert('category|video_sort|unknown' in src, 'VLM prompt must ask for row classification to reject wrong-row 最新/最热')
    _assert('WECHAT_CHANNELS_REQUIRE_SORT_TAB_CONFIRM' in src, 'sort tab confirmation must be configurable and default strict')
    _assert('排序页签确认失败，停止本关键词' in src, 'must stop keyword instead of continuing when 最新/最热 was not confirmed')
    _assert('WECHAT_CHANNELS_TAB_CLICK_MAX_ATTEMPTS", "4"' in src, 'must retry dynamic tabs enough times by default')
    _assert('--tab-probe-only' in src and '不打开视频、不执行互动' in src, 'must support safe live tab-click probe without opening videos or interacting')
    _assert('session_seen_cards = set()' in src, 'must keep per-keyword pre-click card dedup state')
    _assert('mark_card_attempted(session_seen_cards, kw, batch_idx, coords)' in src, 'must skip duplicate search-result card clicks before opening detail')


def test_dynamic_tab_vlm_bbox_validation_rejects_wrong_targets():
    spec = importlib.util.spec_from_file_location("wechat_channels_embodied_test", BOT)
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)

    ok, reason = bot.validate_result_tab_detection(
        "视频号/视频",
        [120, 430, 155, 485],
        {"matched_text": "视频", "row": "category", "confidence": "high"},
    )
    _assert(ok, f'valid video category tab should pass: {reason}')

    ok, reason = bot.validate_result_tab_detection(
        "视频号/视频",
        [120, 430, 155, 560],
        {"matched_text": "图片与视频", "row": "category", "confidence": "high"},
    )
    _assert(not ok and 'text_neighbor_mismatch' in reason, 'must reject 图片与视频 instead of video tab')

    ok, reason = bot.validate_result_tab_detection(
        "最新",
        [122, 260, 155, 320],
        {"matched_text": "最新", "row": "category", "confidence": "high"},
    )
    _assert(not ok and 'wrong_row' in reason, 'must reject 最新 from non-video-sort row')

    ok, reason = bot.validate_result_tab_detection(
        "最热",
        [430, 80, 520, 220],
        {"matched_text": "最热", "row": "video_sort", "confidence": "high"},
    )
    _assert(not ok and ('sort_y_out_of_range' in reason or 'bbox_size_out_of_range' in reason), 'must reject body/card text mistaken for 最热 tab')

    ok, reason = bot.validate_result_tab_detection(
        "最热",
        [170, 205, 202, 255],
        {"matched_text": "最热", "row": "video_sort", "confidence": "medium"},
    )
    _assert(ok, f'valid video sort tab should pass: {reason}')


def test_pre_click_card_attempt_dedup_is_stable():
    spec = importlib.util.spec_from_file_location("wechat_channels_embodied_test_dedup", BOT)
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)

    seen = set()
    coords = [100, 200, 220, 360]
    first, key1 = bot.mark_card_attempted(seen, "四川土地流转", 0, coords)
    second, key2 = bot.mark_card_attempted(seen, "四川土地流转", 0, coords)
    third, key3 = bot.mark_card_attempted(seen, "四川土地流转", 1, coords)
    _assert(first is True and second is False, "same keyword/batch/card must be skipped before opening detail")
    _assert(key1 == key2, "same card must produce stable attempt key")
    _assert(third is True and key3 != key1, "next scrolled batch may try the same coordinate slot")


def test_ensure_video_hot_tabs_retries_until_sort_selected():
    spec = importlib.util.spec_from_file_location("wechat_channels_embodied_test_runtime", BOT)
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)

    clicks = []
    verify_calls = {"视频号/视频": 0, "最新": 0}

    async def fake_reset(*args, **kwargs):
        return True

    async def fake_locate(driver, vision, win_x, win_y, win_w, win_h, tab_name, account_id, fallback_point=None):
        if tab_name == "视频号/视频":
            return (320, 132)
        if tab_name == "最新":
            return (170, 184)
        if tab_name == "最热":
            return (225, 184)
        return None

    async def fake_verify(driver, vision, win_x, win_y, win_w, win_h, tab_name, account_id):
        verify_calls[tab_name] = verify_calls.get(tab_name, 0) + 1
        if tab_name == "视频号/视频":
            return True
        if tab_name == "最新":
            return verify_calls[tab_name] >= 2
        return False

    def fake_click(driver, point, account_id, label="", radius_x=8, radius_y=5, prefer_souyisou=False):
        clicks.append((label, tuple(point)))
        return point

    saved = {
        "reset_result_category_tab_strip": bot.reset_result_category_tab_strip,
        "locate_result_tab_by_screenshot": bot.locate_result_tab_by_screenshot,
        "verify_tab_selected_by_screenshot": bot.verify_tab_selected_by_screenshot,
        "human_click_point": bot.human_click_point,
        "choose_video_sort_tab": bot.choose_video_sort_tab,
        "write_channels_heartbeat": bot.write_channels_heartbeat,
        "log": bot.log,
    }
    try:
        bot.reset_result_category_tab_strip = fake_reset
        bot.locate_result_tab_by_screenshot = fake_locate
        bot.verify_tab_selected_by_screenshot = fake_verify
        bot.human_click_point = fake_click
        bot.choose_video_sort_tab = lambda: "最新"
        bot.write_channels_heartbeat = lambda *args, **kwargs: None
        bot.log = lambda *args, **kwargs: None
        ok = asyncio.run(bot.ensure_video_hot_tabs(object(), None, 0, 0, 777, 923, "1"))
    finally:
        for name, value in saved.items():
            setattr(bot, name, value)

    _assert(ok, 'ensure_video_hot_tabs should retry until latest/hot sort tab is selected')
    labels = [label for label, _ in clicks]
    _assert(labels[0] == "视频页签", f'must click video tab first, got {labels}')
    _assert(labels.count("最新页签") == 2, f'must retry 最新 until selected, got {labels}')


def test_bot_processes_random_5_to_10_videos_and_returns_to_results():
    src = _read(BOT)
    _assert('WECHAT_CHANNELS_VIDEOS_PER_KEYWORD_MIN", "5"' in src, 'per-keyword default minimum must be 5 videos')
    _assert('WECHAT_CHANNELS_VIDEOS_PER_KEYWORD_MAX", "10"' in src, 'per-keyword default maximum must be 10 videos')
    _assert('random.randint(VIDEOS_PER_KEYWORD_MIN, VIDEOS_PER_KEYWORD_MAX)' in src, 'video count must be randomized 5-10')
    _assert('locate_souyisou_video_cards' in src, 'must locate ordered video result cards')
    _assert('open_souyisou_video_card' in src and 'keyword_processed + 1' in src, 'must open videos one by one from search results')
    _assert('extract_video_metadata_and_controls' in src, 'must extract title/author/ASR/controls after opening video')
    _assert('choose_actions_from_metadata' in src, 'must reuse Douyin exposure action decision logic')
    _assert('perform_video_actions' in src, 'must perform like/collect/comment actions')
    _assert('close_current_video' in src, 'must close current video and return to results')
    _assert('update_dedup_cache' in src, 'must persist exposure/ASR/interaction record')


def test_scheduler_runs_default_account_with_configurable_keywords():
    src = _read(SCHEDULER)
    _assert('default_accounts = ["1"]' in src and 'WECHAT_ACTIVE_ACCOUNTS' in src, 'scheduler must default to WeChat Mac desktop account 1 and allow explicit account override')
    _assert('WECHAT_CHANNELS_KEYWORD_ROUNDS", "1"' in src and 'wechat_channels_embodied.py", str(keyword_rounds), account_id' in src, 'scheduler must pass configurable keyword rounds to account process')
    _assert('MIN_SLEEP_SEC = 0' in src and 'MAX_SLEEP_SEC = 0' in src and 'serial_coordinator.acquire_slot("wechat_exposure")' in src, 'scheduler sleep must be delegated to serial coordinator')


def test_channels_exposure_has_real_dedup_before_interaction():
    src = _read(BOT)
    _assert('def normalize_dedup_text' in src, 'must normalize publisher/title/content/date before building dedup keys')
    _assert('def build_video_dedup_key' in src, 'must build stable dedup key from publisher/title/content/publish_date')
    _assert('def check_video_seen' in src, 'must check existing account cache before interacting')
    _assert('"publisher"' in src and '"publish_date"' in src and '"dedup_key"' in src and '"status"' in src, 'cache record must store publisher/title/content/publish_date/dedup_key/status')
    _assert('dedup_result = check_video_seen' in src, 'must run dedup check after metadata/ASR extraction')
    _assert(src.index('dedup_result = check_video_seen') < src.index('desired_actions = choose_actions_from_metadata'), 'dedup check must happen before action decision and clicks')
    _assert('重复视频已跳过互动' in src, 'duplicate hit must skip like/collect/comment and log the skip')
    _assert('metadata_status' in src, 'metadata-insufficient videos must be recorded/skipped safely')


def test_channels_asr_aggressive_coverage_and_cleaning():
    spec = importlib.util.spec_from_file_location("wechat_channels_embodied_test_asr", BOT)
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)

    should, hits = bot.should_trigger_wechat_channels_asr(
        title="普通农村生活记录",
        visible_text="今天聊一下大棚种植",
        author="四川新农人",
        duration=18,
    )
    _assert(should is True and hits, "农业基础词必须触发视频号全文 ASR 覆盖")

    text = "土地留转土地留转。大朋种植要看惠农政测。大朋种植要看惠农政测。三龙政策补帖来了。谢谢关注。"
    cleaned, profile = bot.clean_wechat_asr_text(text)
    _assert("土地流转。" in cleaned, cleaned)
    _assert("土地流转土地流转" not in cleaned, cleaned)
    _assert("大棚种植要看惠农政策" in cleaned, cleaned)
    _assert("三农政策补贴" in cleaned, cleaned)
    _assert(profile.get("removed_duplicates", 0) >= 1, profile)


def test_exposure_page_has_channels_controls():
    html = _read(WEB)
    _assert('💚 视频号曝光自动化' in html, 'exposure page must show WeChat Channels exposure section')
    _assert('startChannelsExposure' in html, 'page must wire single-account channels start buttons')
    _assert('startChannelsExposureScheduler' in html, 'page must wire channels scheduler start button')


if __name__ == '__main__':
    test_bot_uses_douyin_keyword_source_and_souyisou_flow()
    test_dynamic_tab_vlm_bbox_validation_rejects_wrong_targets()
    test_ensure_video_hot_tabs_retries_until_sort_selected()
    test_bot_processes_random_5_to_10_videos_and_returns_to_results()
    test_scheduler_runs_default_account_with_configurable_keywords()
    test_channels_exposure_has_real_dedup_before_interaction()
    test_channels_asr_aggressive_coverage_and_cleaning()
    test_exposure_page_has_channels_controls()
    print('OK: wechat channels exposure souyisou flow regressions passed')
