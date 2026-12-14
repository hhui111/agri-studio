#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
风暴AI · 多AI浏览器圆桌引擎
================================
把能白嫖的网页版 AI（豆包/Kimi/Gemini...）通过持久化登录态自动化，
用于「头脑风暴圆桌」——辉哥抛问题，多个 AI 一起讨论。

纯头脑风暴，不接入任何主业务。

用法：
  # 有头起浏览器让辉哥登录一次（登录态落盘，之后复用）
  python brainstorm_ai_engine.py login --ai kimi

  # 向单个 AI 发问并把答案写到 out.json
  python brainstorm_ai_engine.py ask --ai kimi --prompt "问题" --out /tmp/ans.json

  # 列出所有已配置 AI 及其登录态
  python brainstorm_ai_engine.py status

设计：
- 每个 AI 一个持久化 profile 目录：~/.agri_studio/brainstorm_ai_profiles/<ai>/
- 适配器用候选 selector 列表 + 通用兜底（textarea / contenteditable），抗改版
- login 有头（headless=False）让人工登录；ask 默认有头（更抗风控，可 --headless 切无头）
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

PROFILE_ROOT = Path.home() / ".agri_studio" / "brainstorm_ai_profiles"
PROFILE_ROOT.mkdir(parents=True, exist_ok=True)

# 浏览器可执行文件：默认用 Playwright 自带 Chromium（与日常 Chrome 隔离，不受
# macOS single-instance 劫持）。设 BRAINSTORM_USE_SYSTEM_CHROME=1 时才用系统 Chrome。
SYSTEM_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# 默认使用系统 Chrome：登录态更稳定，也避免 Playwright 升级后旧版 Chromium
# 缓存被清理导致整个圆桌浏览器池无法启动。可显式设为 0 回退 bundled Chromium。
USE_SYSTEM_CHROME = os.getenv("BRAINSTORM_USE_SYSTEM_CHROME", "1") == "1"

# ============ AI 适配器配置 ============
# 每个适配器：登录判定、输入框候选、提交方式、回答区候选、完成判定
AI_ADAPTERS = {
    # ========== 国内直连 ==========
    "doubao": {
        "name": "豆包",
        "url": "https://www.doubao.com/chat/",
        "input_selectors": [
            "textarea[placeholder='发消息...']",
            "div[contenteditable='true']",
            "textarea",
            "[placeholder*='提问']",
        ],
        "answer_selectors": [
            "[class*='answer']",
            "[class*='markdown']",
            "[class*='content']",
        ],
        "needs_login": True,
    },
    "ernie": {
        "name": "文心一言",
        "url": "https://wenxin.baidu.com/",
        "input_selectors": [
            "#chat-textarea",
            "div[contenteditable='true']",
            "textarea",
            "#input-box",
        ],
        "answer_selectors": [
            ".cosd-markdown-content .marklang-paragraph",
            "[class*='markdown-body']",
            "[class*='answer']",
            "[class*='result']",
        ],
        "needs_login": True,
    },
    "kimi": {
        "name": "Kimi",
        "url": "https://www.kimi.com/",
        "input_selectors": [
            ".chat-input-editor[role='textbox']",
            "div[contenteditable='true']",
            "textarea",
            "[data-testid*='input']",
        ],
        "answer_selectors": [
            ".segment-content .paragraph",
            ".paragraph",
            "[class*='markdown']",
            "[class*='segment-content']",
            "[class*='answer']",
        ],
        "needs_login": True,
    },
    "yuanbao": {
        "name": "腾讯元宝",
        "url": "https://yuanbao.tencent.com/chat/",
        "input_selectors": [
            ".ql-editor",
            "div[contenteditable='true']",
            "textarea",
        ],
        "answer_selectors": [
            ".hyc-content-md-done .ybc-p",
            "[class*='markdown']",
            "[class*='answer']",
            "[class*='content']",
        ],
        "needs_login": True,
    },
    "chatglm": {
        "name": "智谱清言",
        "url": "https://chatglm.cn/",
        "input_selectors": [
            "textarea",
            "div[contenteditable='true']",
        ],
        "answer_selectors": [
            ".markdown-body:not(.dr_margin_botttom) p",
            ".markdown-body:not(.dr_margin_botttom)",
        ],
        "needs_login": True,
    },
    "csdn": {
        "name": "CSDN C知道",
        "url": "https://ai.csdn.net/chat/",
        "input_selectors": [
            "textarea[placeholder='输入提问内容…']",
            "textarea",
            "div[contenteditable='true']",
        ],
        "answer_selectors": [
            ".md-render",
            "[class*='markdown']",
            "[class*='answer']",
            "[class*='content']",
        ],
        "needs_login": True,
    },
    "xinghuo": {
        "name": "讯飞星火",
        "url": "https://xinghuo.xfyun.cn/desk",
        "input_selectors": [
            "#askwindow-textarea",
            "div[contenteditable='true']",
            "textarea",
            "[id*='input']",
        ],
        "answer_selectors": [
            "[class*='answer']",
            "[class*='markdown']",
            "[class*='result']",
        ],
        "needs_login": True,
    },
    "baichuan": {
        "name": "百川大模型",
        "url": "https://ying.baichuan-ai.com/chat",
        "input_selectors": [
            "textarea[placeholder='请输入你的医疗问题...']",
            "div[contenteditable='true']",
            "textarea",
        ],
        "answer_selectors": [
            ".assistant .markdown-body",
            "[class*='markdown']",
            "[class*='answer']",
            "[class*='content']",
        ],
        "needs_login": True,
    },
    # ========== 海外（科学上网） ==========
    "duckai": {
        "name": "Duck.ai",
        "url": "https://duck.ai/",
        "input_selectors": [
            "textarea[placeholder='私密地提问任何问题']",
            "textarea",
            "div[contenteditable='true']",
            "[name='q']",
        ],
        "answer_selectors": [
            "[class*='answer']",
            "[class*='markdown']",
            "main",
        ],
        "needs_login": False,
    },
    "huggingchat": {
        "name": "HuggingChat",
        "url": "https://huggingface.co/chat",
        "input_selectors": [
            "textarea[placeholder='Ask anything']",
            "textarea",
            "div[contenteditable='true']",
        ],
        "answer_selectors": [
            ".prose",
            "[class*='prose']",
            "[class*='markdown']",
            "[class*='answer']",
        ],
        "needs_login": True,
    },
    "copilot": {
        "name": "Microsoft Copilot",
        "url": "https://copilot.microsoft.com/",
        "input_selectors": [
            "textarea",
            "div[contenteditable='true']",
            "[role='textbox']",
        ],
        "answer_selectors": [
            "[class*='response']",
            "[class*='markdown']",
            "[class*='answer']",
        ],
        "needs_login": True,
    },
    "chatgpt": {
        "name": "ChatGPT",
        "url": "https://chatgpt.com/",
        "input_selectors": [
            "div[contenteditable='true']",
            "textarea",
            "[data-id='prompt-textarea']",
        ],
        "answer_selectors": [
            ".markdown",
            "[data-message-author-role='assistant']",
            "[class*='answer']",
        ],
        "needs_login": True,
    },
    "gemini": {
        "name": "Gemini",
        "url": "https://gemini.google.com/app",
        "input_selectors": [
            "div[contenteditable='true']",
            "textarea",
            "rich-textarea div[contenteditable='true']",
        ],
        "answer_selectors": [
            "message-content",
            "[class*='markdown']",
            "[class*='response']",
        ],
        "needs_login": True,
    },
    "grok": {
        "name": "Grok",
        "url": "https://grok.com/",
        "input_selectors": [
            "textarea[aria-label='向 Grok 提任何问题']",
            "div[contenteditable='true']",
            "textarea",
            "[role='textbox']",
        ],
        "answer_selectors": [
            "[class*='markdown']",
            "[data-testid='answer']",
            "[role='article']",
        ],
        "needs_login": True,
    },
    "meta": {
        "name": "Meta AI",
        "url": "https://www.meta.ai/",
        "input_selectors": [
            "input[aria-label='问问 Meta AI']",
            "textarea",
            "div[contenteditable='true']",
            "[role='textbox']",
        ],
        "answer_selectors": [
            "[class*='message']",
            "[class*='markdown']",
            "[class*='answer']",
        ],
        "needs_login": False,
    },
    "metaso": {
        "name": "秘塔AI搜索",
        "url": "https://metaso.cn/",
        "input_selectors": [
            "textarea[placeholder*='Enter键发送']",
            "textarea[placeholder='请输入您的问题']",
            "textarea",
            "[role='textbox']",
        ],
        "answer_selectors": [
            ".markdown-body",
            ".markdown-body p",
        ],
        "needs_login": False,
    },
    "gptoss120": {
        "name": "GPT-OSS 120B（Ollama Cloud）",
        "url": "",
        "input_selectors": [],
        "answer_selectors": [],
        "needs_login": False,
        "direct_only": True,
        "ollama_model": "gpt-oss:120b-cloud",
    },
    "gptoss20": {
        "name": "GPT-OSS 20B（Ollama Cloud）",
        "url": "",
        "input_selectors": [],
        "answer_selectors": [],
        "needs_login": False,
        "direct_only": True,
        "ollama_model": "gpt-oss:20b-cloud",
    },
}

# 所有已配置成员都必须保留在圆桌中；具体可用性由逐站健康探测决定，
# 不能用缩减白名单掩盖适配器故障。
ROUND_TABLE_AIS = tuple(AI_ADAPTERS.keys())
WEB_AIS = tuple(
    ai for ai, cfg in AI_ADAPTERS.items() if not cfg.get("direct_only")
)
STABLE_ROUNDTABLE_AIS = (
    "ernie", "kimi", "yuanbao", "chatglm", "csdn",
    "gemini", "metaso", "gptoss120", "gptoss20",
)

_ANSWER_NOISE = (
    "登录后使用", "请先登录", "扫码登录", "用户协议", "隐私政策",
    "javascript is disabled", "enable javascript", "cookie policy",
    "正在加载", "生成思维导图", "gemini 说", "chatglm",
    "当前内容为空，请重新生成", "本次回答已被终止", "重新回答",
    "正在思考", "thinking", "暂时无法使用 duck.ai", "aichat-error@duckduckgo.com",
    "sorry, duck.ai is temporarily unavailable",
)

_ROUND_TABLE_FILLER = (
    "让我先搜索一下", "让我搜索一下", "如果你愿意，我可以",
    "需要我为你", "下面我为你梳理", "我可以按你的情况",
)


def is_meaningful_answer(answer: str, prompt: str = "") -> bool:
    """过滤空回答、登录页文案、导航区文本和原问题回显。"""
    text = " ".join(str(answer or "").split()).strip()
    if len(text) < 4:
        return False
    lowered = text.lower()
    if any(noise in lowered for noise in _ANSWER_NOISE):
        return False
    clean_prompt = " ".join(str(prompt or "").split()).strip()
    if clean_prompt and text == clean_prompt:
        return False
    return True


def is_substantive_answer(answer: str, prompt: str = "") -> bool:
    """圆桌观点必须有实际论证，不能只是思考状态、开场白或后续服务邀请。"""
    if not is_meaningful_answer(answer, prompt):
        return False
    text = " ".join(str(answer or "").split()).strip()
    # 连通性测试允许按要求返回短句；真实圆桌问题必须给出有内容的观点。
    if any(marker in str(prompt or "") for marker in ("请只回答", "连接正常")):
        return True
    lowered = text.lower()
    if len(text) < 100:
        return False
    # 只拦截以“纯开场/纯邀约”起头的回复。完整答案结尾常带“如果你愿意，我可以…”，
    # 不能因为这句客套话把前面数千字有效内容整体误杀。
    if any(lowered.startswith(filler) for filler in _ROUND_TABLE_FILLER):
        return False
    return True

STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});
window.chrome = window.chrome || { runtime: {} };
"""


def _profile_dir(ai: str) -> Path:
    d = PROFILE_ROOT / ai
    d.mkdir(parents=True, exist_ok=True)
    return d


def _launch(p, ai: str, headless: bool):
    kwargs = dict(
        user_data_dir=str(_profile_dir(ai)),
        headless=headless,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-infobars",
            "--no-sandbox",
            "--disable-dev-shm-usage",
        ],
        locale="zh-CN",
        viewport={"width": 1280, "height": 900},
    )
    if USE_SYSTEM_CHROME and os.path.exists(SYSTEM_CHROME):
        kwargs["executable_path"] = SYSTEM_CHROME
    ctx = p.chromium.launch_persistent_context(**kwargs)
    ctx.add_init_script(STEALTH_JS)
    return ctx


def _find_first(page, selectors, timeout_ms=8000, add_generic_inputs=True):
    """按候选顺序找第一个可见元素。"""
    selectors = list(selectors or [])
    if add_generic_inputs:
        selectors += [
            "[role='textbox']",
            ".ProseMirror[contenteditable='true']",
            "[contenteditable='true']",
            "textarea",
        ]
    deadline = time.time() + timeout_ms / 1000.0
    while time.time() < deadline:
        for sel in selectors:
            try:
                els = page.query_selector_all(sel)
                for el in els:
                    if el.is_visible():
                        return el
            except Exception:
                continue
        time.sleep(0.4)
    return None


def _goto_with_retry(page, url: str, timeout_ms=60000, attempts=3):
    """网页 AI 偶发断连时重试，避免一次 ERR_CONNECTION_CLOSED 判死。"""
    last_error = None
    for attempt in range(attempts):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            return
        except Exception as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
    raise last_error


def _element_text(el):
    try:
        return (el.input_value() or "").strip()
    except Exception:
        try:
            return (el.inner_text() or "").strip()
        except Exception:
            return ""


def _submit_prompt(page, box, prompt: str):
    """兼容 Enter 提交和发送按钮提交；输入框未清空说明 Enter 没生效。"""
    try:
        box.fill(prompt)
    except Exception:
        page.keyboard.type(prompt, delay=8)
    time.sleep(0.5)
    page.keyboard.press("Enter")
    time.sleep(1.0)
    if prompt not in _element_text(box):
        return

    direct_send = _find_first(
        page,
        ["button[aria-label='发送消息']"],
        timeout_ms=2000,
        add_generic_inputs=False,
    )
    if direct_send:
        try:
            direct_send.click(force=True, timeout=5000)
            time.sleep(1.0)
            if prompt not in _element_text(box):
                return
        except Exception:
            pass

    # 部分新版站点的发送按钮没有 aria-label/class 语义；
    # 从编辑器向上寻找最近的按钮容器，点击其中最后一个可用按钮（右侧发送箭头）。
    try:
        clicked = box.evaluate(
            """el => {
              let node = el;
              for (let depth = 0; node && depth < 8; depth++, node = node.parentElement) {
                const buttons = [...node.querySelectorAll('button')].filter(btn => {
                  const rect = btn.getBoundingClientRect();
                  return !btn.disabled && rect.width > 0 && rect.height > 0;
                });
                if (buttons.length) {
                  buttons[buttons.length - 1].click();
                  return true;
                }
              }
              return false;
            }"""
        )
        if clicked:
            time.sleep(1.0)
            if prompt not in _element_text(box):
                return
    except Exception:
        pass

    send_selectors = [
        "button[type='submit']",
        "button[aria-label='发送消息']",
        "button[aria-label*='发送']",
        "button[aria-label*='Send']",
        "[data-testid*='send']",
        "button[class*='send']",
        "[class*='send'] button",
    ]
    send = _find_first(
        page, send_selectors, timeout_ms=3000, add_generic_inputs=False
    )
    if send:
        send.click(force=True, timeout=5000)


def _login_required(page) -> bool:
    """识别登录遮罩，避免把手机号/验证码输入框当成聊天输入框。"""
    try:
        body = " ".join((page.locator("body").inner_text(timeout=3000) or "").split())
    except Exception:
        return False
    markers = ("微信扫码登录", "手机号登录", "请输入手机号", "获取验证码")
    return sum(marker in body for marker in markers) >= 2


def _empty_response_detected(page) -> bool:
    """厂商页面明确显示生成空内容时，返回可行动错误而不是笼统超时。"""
    try:
        body = " ".join((page.locator("body").inner_text(timeout=3000) or "").split())
    except Exception:
        return False
    return "当前内容为空，请重新生成" in body


def _page_is_generating(page) -> bool:
    """网页仍在生成时禁止把短暂停顿的思考文本误判为最终答案。"""
    try:
        body = " ".join((page.locator("body").inner_text(timeout=1500) or "").split())
    except Exception:
        return False
    return any(marker in body for marker in ("回答中", "停止生成", "Stop generating"))


def _prepare_page(page, ai: str):
    """处理首次引导页，确保进入真正的聊天输入界面。"""
    if ai == "xinghuo":
        # 已进入工作台时不要再点击页面内同名推荐入口。
        if "/desk" in page.url or _find_first(
            page, AI_ADAPTERS[ai]["input_selectors"],
            timeout_ms=1500, add_generic_inputs=False,
        ):
            return
        for label in ("立即对话", "立即体验"):
            try:
                buttons = page.get_by_text(label, exact=True)
                for index in range(buttons.count()):
                    button = buttons.nth(index)
                    if button.is_visible():
                        button.click(force=True, timeout=5000)
                        time.sleep(5)
                        return
            except Exception:
                pass
    elif ai == "duckai":
        try:
            consent = page.get_by_text("同意并继续", exact=True)
            if consent.count() and consent.first.is_visible():
                consent.first.click(force=True, timeout=5000)
                time.sleep(2)
        except Exception:
            pass
    elif ai == "huggingchat":
        try:
            start = page.get_by_text("Start chatting", exact=True)
            if start.count() and start.first.is_visible():
                start.first.click(force=True, timeout=5000)
                time.sleep(2)
        except Exception:
            pass


def _handle_post_submit(page, ai: str):
    """处理只有首次发送后才出现的确认弹层。"""
    if ai == "duckai":
        try:
            consent = page.get_by_text("同意并继续", exact=True)
            if consent.count() and consent.first.is_visible():
                consent.first.click(force=True, timeout=5000)
                time.sleep(2)
                return True
        except Exception:
            pass
    elif ai == "huggingchat":
        try:
            start = page.get_by_text("Start chatting", exact=True)
            if start.count() and start.first.is_visible():
                start.first.click(force=True, timeout=5000)
                time.sleep(2)
                return True
        except Exception:
            pass
    return False


def cmd_login(ai: str):
    from playwright.sync_api import sync_playwright
    cfg = AI_ADAPTERS[ai]
    print(f"🔐 打开 {cfg['name']} ({cfg['url']}) —— 请在弹出的浏览器里完成登录（扫码/输密码）。")
    print("   登录完成后，回到本终端按 Enter 保存登录态并退出。")
    with sync_playwright() as p:
        ctx = _launch(p, ai, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(cfg["url"], wait_until="domcontentloaded", timeout=60000)
        try:
            input("\n>>> 登录完成后按 Enter 关闭并保存... ")
        except (EOFError, KeyboardInterrupt):
            pass
        ctx.close()
    print(f"✅ {cfg['name']} 登录态已保存到 {_profile_dir(ai)}")


def cmd_ask(ai: str, prompt: str, out_path: str, headless: bool, wait_sec: int):
    from playwright.sync_api import sync_playwright
    cfg = AI_ADAPTERS[ai]
    result = {"ai": ai, "name": cfg["name"], "success": False, "answer": "", "error": "", "elapsed": 0}
    t0 = time.time()
    try:
        with sync_playwright() as p:
            ctx = _launch(p, ai, headless=headless)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            _goto_with_retry(page, cfg["url"])
            time.sleep(3.0)
            _prepare_page(page, ai)

            if _login_required(page):
                result["error"] = "登录已过期，请重新登录"
                ctx.close()
                _dump(result, out_path, t0)
                return result
            box = _find_first(page, cfg["input_selectors"], timeout_ms=12000)
            if not box:
                result["error"] = (
                    "登录已过期，请重新登录"
                    if _login_required(page)
                    else "未找到输入框（可能未登录或页面改版）"
                )
                ctx.close()
                _dump(result, out_path, t0)
                return result

            box.click(force=True, timeout=5000)
            time.sleep(0.5)
            baseline = _answer_candidates(page, cfg["answer_selectors"])
            baseline_url = page.url
            _submit_prompt(page, box, prompt)
            if _handle_post_submit(page, ai):
                box = _find_first(page, cfg["input_selectors"], timeout_ms=8000)
                if box:
                    box.click(force=True, timeout=5000)
                    _submit_prompt(page, box, prompt)
            time.sleep(1.0)
            if _login_required(page):
                result["error"] = "登录已过期，请重新登录"
                ctx.close()
                _dump(result, out_path, t0)
                return result

            # 等待回答生成：轮询回答区文本稳定
            answer = _wait_answer(
                page, cfg["answer_selectors"], wait_sec, baseline, baseline_url
            )
            result["answer"] = answer
            result["success"] = is_meaningful_answer(answer, prompt)
            result["answer_url"] = page.url
            result["sources"] = _extract_sources(page, cfg["answer_selectors"], answer)
            if not result["success"]:
                result["error"] = (
                    "厂商网页生成了空内容，请稍后重试或配置官方 API"
                    if _empty_response_detected(page)
                    else "回答为空、超时或仅抓到网页无效文字"
                )
            ctx.close()
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
    _dump(result, out_path, t0)
    return result


def _answer_candidates(page, selectors):
    """读取当前回答候选文本，去重并排除过短的页面碎片。"""
    texts = []
    seen = set()
    for sel in selectors:
        try:
            for el in reversed(page.query_selector_all(sel)):
                text = (el.inner_text() or "").strip()
                if len(text) >= 2 and text not in seen:
                    seen.add(text)
                    texts.append(text)
        except Exception:
            continue
    return texts


def _extract_sources(page, selectors, answer):
    """从最终回答节点及其近邻容器提取真实 HTTP 引用链接。"""
    if not answer:
        return []
    found = []
    seen = set()
    needle = " ".join(str(answer).split())[:160]
    for sel in selectors:
        try:
            for el in page.query_selector_all(sel):
                text = " ".join((el.inner_text() or "").split())
                if not text or (needle not in text and text[:120] not in needle):
                    continue
                scope = el
                for _ in range(4):
                    links = scope.query_selector_all("a[href]")
                    for link in links:
                        href = (link.get_attribute("href") or "").strip()
                        if not href.startswith(("http://", "https://")) or href in seen:
                            continue
                        seen.add(href)
                        title = " ".join((link.inner_text() or "").split()).strip()
                        found.append({"title": title[:120] or "引用来源", "url": href})
                        if len(found) >= 8:
                            return found
                    scope = scope.query_selector("xpath=..")
                    if scope is None:
                        break
        except Exception:
            continue
    # 部分搜索站把引用做成按钮而非 <a>，但正文会列出官方域名。
    for domain in re.findall(
        r"(?<![@\w])(?:https?://)?([a-z0-9][a-z0-9.-]*\.(?:gov\.cn|com\.cn|org\.cn|cn|com|org))(?:/[^\s，。；、）)]*)?",
        str(answer or ""),
        flags=re.IGNORECASE,
    ):
        url = "https://" + domain.lower().rstrip(".,")
        if url in seen:
            continue
        seen.add(url)
        found.append({"title": domain, "url": url})
        if len(found) >= 8:
            break
    return found


def _wait_answer(page, selectors, wait_sec, baseline=None, baseline_url=""):
    """只等待提交后新增/变化的回答，禁止把首页导航或历史回答当成新答案。"""
    deadline = time.time() + wait_sec
    baseline = set(baseline or ())
    last_text = ""
    stable = 0
    while time.time() < deadline:
        time.sleep(2.0)
        if _page_is_generating(page):
            stable = 0
            continue
        # 新会话 URL 出现后，旧页面的同文答案不再属于基线。否则用户重复问同一
        # 问题时，新答案与旧答案文本完全相同，会被误判成“没有新回答”。
        active_baseline = (
            baseline
            if not baseline_url or getattr(page, "url", baseline_url) == baseline_url
            else set()
        )
        changed = [
            text for text in _answer_candidates(page, selectors)
            if text not in active_baseline and is_meaningful_answer(text)
        ]
        # 同一回答常同时命中外层/内层多个节点；取最长正文，避免只抓到开场句。
        cur = max(changed, key=len) if changed else ""
        if cur and cur == last_text:
            stable += 1
            # 网页模型检索或思考时会短暂停顿，至少稳定 8 秒才视为完成。
            if stable >= 4:
                return cur
        else:
            stable = 0
        last_text = cur
    return last_text


def _dump(result, out_path, t0):
    result["elapsed"] = round(time.time() - t0, 1)
    if out_path:
        try:
            Path(out_path).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            print(f"写结果失败: {e}", file=sys.stderr)
    print(json.dumps(result, ensure_ascii=False))


def cmd_status():
    rows = []
    for ai in ROUND_TABLE_AIS:
        cfg = AI_ADAPTERS[ai]
        if cfg.get("direct_only"):
            rows.append({
                "ai": ai, "name": cfg["name"], "needs_login": False,
                "profile_ready": True, "profile_dir": "",
            })
            continue
        pdir = _profile_dir(ai)
        # 简单判定：profile 目录有 Default/Cookies 视为登录过
        logged = (pdir / "Default" / "Cookies").exists() or (pdir / "Default" / "Network" / "Cookies").exists()
        rows.append({
            "ai": ai, "name": cfg["name"], "needs_login": cfg["needs_login"],
            "profile_ready": logged, "profile_dir": str(pdir),
        })
    print(json.dumps({"adapters": rows}, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_login = sub.add_parser("login")
    p_login.add_argument("--ai", required=True, choices=list(AI_ADAPTERS.keys()))

    p_ask = sub.add_parser("ask")
    p_ask.add_argument("--ai", required=True, choices=list(AI_ADAPTERS.keys()))
    p_ask.add_argument("--prompt", required=True)
    p_ask.add_argument("--out", default="")
    p_ask.add_argument("--headless", action="store_true")
    p_ask.add_argument("--wait", type=int, default=60)

    sub.add_parser("status")

    args = ap.parse_args()
    if args.cmd == "login":
        cmd_login(args.ai)
    elif args.cmd == "ask":
        cmd_ask(args.ai, args.prompt, args.out, args.headless, args.wait)
    elif args.cmd == "status":
        cmd_status()


if __name__ == "__main__":
    main()
