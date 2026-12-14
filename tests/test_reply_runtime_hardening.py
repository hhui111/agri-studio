import json

import api_social


def test_strip_platform_boilerplate_keeps_customer_message():
    text = "客户：四川有20亩地想出租\n客户：互联网新闻信息服务许可证 11220230001\n客户：隐私政策"
    cleaned = api_social.strip_platform_boilerplate(text)
    assert "四川有20亩地想出租" in cleaned
    assert "许可证" not in cleaned
    assert "隐私政策" not in cleaned


def test_platform_boilerplate_candidate_is_rejected():
    assert api_social.is_platform_boilerplate_candidate({"message": "违法和不良信息举报 400-140-2108"})
    assert not api_social.is_platform_boilerplate_candidate({"message": "想在成都附近找50亩地"})


def test_reply_status_is_day_scoped(tmp_path, monkeypatch):
    state_file = tmp_path / "reply_status.json"
    state_file.write_text(json.dumps({"date": "2026-08-20", "items": {"old": {"status": "已回复"}}}), encoding="utf-8")
    monkeypatch.setattr(api_social, "REPLY_STATUS_FILE", state_file)
    monkeypatch.setattr(api_social, "today_date", lambda: "2026-08-21")
    assert api_social.load_reply_status_state() == {}


def test_process_match_ignores_shell_diagnostic(monkeypatch):
    ps_output = "\n".join([
        "user 101 0 0 0 0 ?? S 10:00AM 0:00 /bin/zsh -c sed douyin_reply_bot.py",
        "user 202 0 0 0 0 ?? S 10:00AM 0:01 /usr/bin/python3 /tmp/douyin_reply_bot.py 2",
    ])

    class Result:
        stdout = ps_output

    monkeypatch.setattr(api_social.subprocess, "run", lambda *args, **kwargs: Result())
    assert api_social.find_processes_containing("douyin_reply_bot.py") == [202]
