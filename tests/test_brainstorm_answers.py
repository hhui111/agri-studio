import brainstorm_ai_engine as engine
import api_brainstorm
import json


def test_roundtable_exposes_every_configured_member():
    assert engine.ROUND_TABLE_AIS == tuple(engine.AI_ADAPTERS.keys())
    assert len(engine.ROUND_TABLE_AIS) == 18
    assert {"gptoss120", "gptoss20"}.issubset(engine.ROUND_TABLE_AIS)
    assert len(engine.STABLE_ROUNDTABLE_AIS) == 9
    assert "qwen" not in engine.STABLE_ROUNDTABLE_AIS
    assert "deepseek" not in engine.STABLE_ROUNDTABLE_AIS
    assert "deepseek" not in engine.ROUND_TABLE_AIS
    assert "baichuan" not in engine.STABLE_ROUNDTABLE_AIS
    assert "doubao" not in engine.STABLE_ROUNDTABLE_AIS
    assert "huggingchat" not in engine.STABLE_ROUNDTABLE_AIS
    assert "chatglm" in engine.STABLE_ROUNDTABLE_AIS
    assert "metaso" in engine.STABLE_ROUNDTABLE_AIS
    assert engine.AI_ADAPTERS["metaso"]["needs_login"] is False


def test_answer_quality_rejects_page_noise_and_accepts_real_answer():
    assert not engine.is_meaningful_answer("请先登录，扫码登录后使用全部功能")
    assert not engine.is_meaningful_answer("ChatGLM")
    assert not engine.is_meaningful_answer(
        "抱歉……暂时无法使用 Duck.ai。如果仍有问题，请发送邮件到 "
        "aichat-error@duckduckgo.com"
    )
    assert not engine.is_meaningful_answer("如何提高农业信息付费转化？", "如何提高农业信息付费转化？")
    assert engine.is_meaningful_answer(
        "建议把资源完整度、联系方式可信度和购买次数作为排序信号，优先展示可直接成交的信息商品。"
    )
    assert engine.is_meaningful_answer("连接正常")
    assert not engine.is_substantive_answer("Thinking", "在成都可以做好外贸不？怎么做？")
    assert not engine.is_substantive_answer(
        "让我先搜索一下成都外贸的相关信息。", "在成都可以做好外贸不？怎么做？"
    )
    assert not engine.is_substantive_answer(
        "如果你愿意，我可以按你的情况给你排一个执行清单，帮助你进一步分析。",
        "在成都可以做好外贸不？怎么做？",
    )
    assert engine.is_substantive_answer(
        "在成都做外贸可行，建议优先利用中欧班列和川渝产业带，从一个熟悉品类、"
        "一个目标国家开始验证。前三个月先用领英和独立站开发客户，跑通样品、"
        "收款、报关和物流闭环后再扩团队，避免一开始投入多个平台导致成本失控。",
        "在成都可以做好外贸不？怎么做？",
    )
    assert engine.is_substantive_answer(
        "全球贸易统计应以联合国 Comtrade、WTO 和各国海关公布的数据为准。"
        "分析时需要统一商品编码、统计年度、进口额币种和伙伴国口径，先对总额做"
        "交叉核验，再按 HS2 与 HS4 分类识别主要商品和同比变化。对尚未发布完整"
        "年度数据的国家，应明确标注缺失月份，禁止拿部分年度数据直接比较。"
        "如果你愿意，我可以继续整理各国明细。",
        "最近一年全球各国的贸易进口商品统计",
    )


def test_wait_answer_ignores_page_text_present_before_submit(monkeypatch):
    snapshots = iter([
        ["快速\nPPT 生成\n图像生成\n帮我写作"],
        ["快速\nPPT 生成\n图像生成\n帮我写作", "连接正常，这是本轮新回答。内容足够完整。"],
        ["快速\nPPT 生成\n图像生成\n帮我写作", "连接正常，这是本轮新回答。内容足够完整。"],
        ["快速\nPPT 生成\n图像生成\n帮我写作", "连接正常，这是本轮新回答。内容足够完整。"],
        ["快速\nPPT 生成\n图像生成\n帮我写作", "连接正常，这是本轮新回答。内容足够完整。"],
        ["快速\nPPT 生成\n图像生成\n帮我写作", "连接正常，这是本轮新回答。内容足够完整。"],
    ])
    monkeypatch.setattr(engine, "_answer_candidates", lambda *_: next(snapshots))
    monkeypatch.setattr(engine.time, "sleep", lambda *_: None)

    answer = engine._wait_answer(
        object(),
        ["fake"],
        10,
        baseline=["快速\nPPT 生成\n图像生成\n帮我写作"],
    )
    assert answer == "连接正常，这是本轮新回答。内容足够完整。"


def test_wait_answer_accepts_same_text_after_new_conversation_url(monkeypatch):
    class Page:
        url = "https://chat.example/new"

    monkeypatch.setattr(
        engine, "_answer_candidates", lambda *_: ["与上一轮文字完全相同的有效回答"]
    )
    monkeypatch.setattr(engine.time, "sleep", lambda *_: None)

    answer = engine._wait_answer(
        Page(),
        ["fake"],
        10,
        baseline=["与上一轮文字完全相同的有效回答"],
        baseline_url="https://chat.example/old",
    )
    assert answer == "与上一轮文字完全相同的有效回答"


def test_roundtable_doubao_member_uses_web_daemon_not_paid_api(monkeypatch):
    monkeypatch.setattr(
        api_brainstorm,
        "_direct_api_ask",
        lambda *_: (_ for _ in ()).throw(AssertionError("豆包成员不应调用付费 API")),
    )
    monkeypatch.setattr(api_brainstorm, "_ensure_daemon", lambda: True)
    monkeypatch.setattr(
        api_brainstorm,
        "_daemon_ask",
        lambda ai, prompt, wait: {
            "ai": ai,
            "name": "豆包",
            "success": True,
            "answer": "豆包网页版已返回完整观点，包含明确建议、执行路径、风险提醒和下一步行动。",
        },
    )
    monkeypatch.setattr(
        engine,
        "is_substantive_answer",
        lambda answer, prompt="": bool(answer),
    )

    result = api_brainstorm._ask_one("doubao", "测试豆包网页版路由", 30)

    assert result["success"] is True
    assert result["via"] == "daemon"


def test_extract_sources_turns_official_domains_into_clickable_links():
    class EmptyPage:
        def query_selector_all(self, _selector):
            return []

    sources = engine._extract_sources(
        EmptyPage(),
        [".markdown-body"],
        "政策可在成都市商务局官网 sww.chengdu.gov.cn 和四川农业农村厅 "
        "nynct.sc.gov.cn 查询。",
    )

    assert sources == [
        {"title": "sww.chengdu.gov.cn", "url": "https://sww.chengdu.gov.cn"},
        {"title": "nynct.sc.gov.cn", "url": "https://nynct.sc.gov.cn"},
    ]


def test_generic_input_fallback_never_uses_plain_text_inputs():
    class Page:
        def __init__(self):
            self.queries = []

        def query_selector_all(self, selector):
            self.queries.append(selector)
            return []

    page = Page()
    engine._find_first(page, [], timeout_ms=5)

    assert "input[type='text']" not in page.queries


def test_login_overlay_is_reported_before_chat_input_search():
    class Body:
        def inner_text(self, timeout=0):
            return "微信扫码登录 手机号登录 请输入手机号 获取验证码"

    class Page:
        def locator(self, selector):
            assert selector == "body"
            return Body()

    assert engine._login_required(Page()) is True


def test_generation_marker_prevents_early_answer(monkeypatch):
    class Body:
        calls = 0

        def inner_text(self, timeout=0):
            self.calls += 1
            return "回答中" if self.calls <= 2 else "回答完成"

    class Page:
        url = "https://chat.example/new"
        body = Body()

        def locator(self, selector):
            assert selector == "body"
            return self.body

    snapshots = iter([
        ["这只是尚未完成的思考过程，不能提前作为最终答案返回。"],
        ["连接正常，这是已经生成完成的最终回答。"],
        ["连接正常，这是已经生成完成的最终回答。"],
        ["连接正常，这是已经生成完成的最终回答。"],
        ["连接正常，这是已经生成完成的最终回答。"],
        ["连接正常，这是已经生成完成的最终回答。"],
    ])
    monkeypatch.setattr(engine, "_answer_candidates", lambda *_: next(snapshots))
    monkeypatch.setattr(engine.time, "sleep", lambda *_: None)

    answer = engine._wait_answer(Page(), ["fake"], 10)

    assert answer == "连接正常，这是已经生成完成的最终回答。"



def test_omniroute_chat_returns_actual_routed_model(monkeypatch):
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "http://127.0.0.1:20128/v1")
    monkeypatch.setenv("BRAINSTORM_OMNIROUTE_MODEL", "auto/best-free")
    captured = {}

    class Response:
        headers = {"X-OmniRoute-Cache": "MISS"}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps({
                "model": "big-pickle",
                "choices": [{"message": {"content": "路由回答"}}],
            }).encode("utf-8")

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["payload"] = json.loads(request.data)
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr(api_brainstorm.urllib.request, "urlopen", fake_urlopen)

    result = api_brainstorm._omniroute_chat("测试路由", max_tokens=321)

    assert result["success"] is True
    assert result["answer"] == "路由回答"
    assert result["requested_model"] == "auto/best-free"
    assert result["model"] == "big-pickle"
    assert result["via"] == "omniroute"
    assert captured["url"] == "http://127.0.0.1:20128/v1/chat/completions"
    assert captured["payload"]["max_tokens"] == 321


def test_brainstorm_chat_uses_llm_chain(monkeypatch):
    import llm_router
    monkeypatch.setattr(
        llm_router,
        "complete",
        lambda *_args, **_kwargs: {
            "success": True, "text": "链上回答", "provider": "cliapi", "model": "gemini-3-flash"
        },
    )

    result = api_brainstorm.brainstorm_chat({"prompt": "测试"})

    assert result["success"] is True
    assert result["answer"] == "链上回答"
    assert result["via"] == "cliapi"
    assert result["model"] == "gemini-3-flash"


def test_roundtable_keeps_failures_for_frontend_diagnostics(monkeypatch):
    monkeypatch.setattr(api_brainstorm, "_collect_verification_sources", lambda *_: [])
    monkeypatch.setattr(
        api_brainstorm,
        "_ask_one",
        lambda ai, *_: {
            "ai": ai,
            "name": engine.AI_ADAPTERS[ai]["name"],
            "success": False,
            "answer": "",
            "error": "登录已过期",
        },
    )
    monkeypatch.setattr(api_brainstorm, "_write_roundtable_log", lambda *_args: None)

    result = api_brainstorm.brainstorm_roundtable({
        "prompt": "测试",
        "ais": ["chatglm"],
        "summarize": False,
        "wait_sec": 15,
    })

    assert result["success"] is True
    assert result["responses"] == []
    assert result["failures"] == [{
        "ai": "chatglm",
        "name": "智谱清言",
        "error": "登录已过期",
    }]


def test_brainstorm_history_reads_newest_first_and_keeps_full_result(monkeypatch, tmp_path):
    log = tmp_path / "runs.jsonl"
    rows = [
        {"ts": "2026-07-30T08:00:00+0800", "prompt": "旧问题", "ais": ["kimi"], "results": []},
        {
            "ts": "2026-07-30T09:00:00+0800", "prompt": "新问题",
            "ais": ["kimi"], "elapsed": 12.3,
            "results": [{"ai": "kimi", "name": "Kimi", "success": True, "answer": "完整回答"}],
            "summary": "综合结论",
        },
    ]
    log.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8")
    monkeypatch.setattr(api_brainstorm, "RUN_LOG", log)

    result = api_brainstorm.brainstorm_history({"limit": 10})

    assert result["success"] is True
    assert [row["prompt"] for row in result["history"]] == ["新问题", "旧问题"]
    assert result["history"][0]["has_full_result"] is True
    assert result["history"][0]["responses"][0]["answer"] == "完整回答"


def test_brainstorm_history_delete_archives_before_rewrite(monkeypatch, tmp_path):
    log = tmp_path / "runs.jsonl"
    archive = tmp_path / "deleted.jsonl"
    rows = [
        {"ts": "2026-07-30T08:00:00+0800", "prompt": "保留", "results": []},
        {"ts": "2026-07-30T09:00:00+0800", "prompt": "删除", "results": []},
    ]
    log.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
    monkeypatch.setattr(api_brainstorm, "RUN_LOG", log)
    monkeypatch.setattr(api_brainstorm, "DELETED_RUN_LOG", archive)
    target = api_brainstorm.brainstorm_history({"limit": 10})["history"][0]

    result = api_brainstorm.brainstorm_history_delete({"id": target["id"]})

    assert result == {"success": True, "deleted_count": 1, "recoverable": True}
    assert "保留" in log.read_text(encoding="utf-8")
    assert "删除" not in log.read_text(encoding="utf-8")
    assert "删除" in archive.read_text(encoding="utf-8")
