#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
风暴AI · 常驻浏览器池守护进程
================================
把「每次问都新起浏览器」改成「每个AI一个常驻无头浏览器worker，复用会话」。
省掉冷启动（占了单次耗时的大头），并降低反复重建会话触发风控的概率。

架构：
- 每个 AI 一个专属 worker 线程（Playwright sync API 不能跨线程，故一线程一浏览器）
- worker 懒加载：首次收到任务才启动浏览器，之后常驻复用同一个 page
- 主线程跑一个 stdlib HTTP server，收 ask 请求 → 投递给对应 worker 队列 → 等结果
- 空闲超时（默认30分钟）自动关闭浏览器省内存，下次再懒加载

HTTP 接口（仅监听 127.0.0.1）：
  POST /ask     {ai, prompt, wait}      -> {ai, success, answer, error, elapsed}
  POST /release {ai}                    -> 关闭该AI浏览器（登录前释放profile锁用）
  GET  /health                          -> {ok, workers:{ai:state}}

用法：
  python brainstorm_ai_daemon.py            # 前台
  python brainstorm_ai_daemon.py --port 8898
"""
import argparse
import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import brainstorm_ai_engine as engine

DEFAULT_PORT = 8898
IDLE_TIMEOUT = 30 * 60  # 空闲30分钟关浏览器


class AIWorker(threading.Thread):
    """单个AI的常驻浏览器worker。一线程一浏览器一page，复用会话。"""

    def __init__(self, ai: str):
        super().__init__(daemon=True)
        self.ai = ai
        self.cfg = engine.AI_ADAPTERS[ai]
        self.inbox = queue.Queue()
        self._p = None
        self._ctx = None
        self._page = None
        self._last_used = 0
        self.state = "idle"       # idle | ready | busy | error
        self._stop = False

    # ---------- 浏览器生命周期 ----------
    def _ensure_browser(self):
        if self._page is not None:
            return
        from playwright.sync_api import sync_playwright
        self._p = sync_playwright().start()
        self._ctx = engine._launch(self._p, self.ai, headless=True)
        self._page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
        self._page.goto(self.cfg["url"], wait_until="domcontentloaded", timeout=60000)
        time.sleep(2.0)
        self.state = "ready"

    def _teardown(self):
        try:
            if self._ctx:
                self._ctx.close()
        except Exception:
            pass
        try:
            if self._p:
                self._p.stop()
        except Exception:
            pass
        self._p = self._ctx = self._page = None
        self.state = "idle"

    # ---------- 一次问答（复用常驻page，开新对话）----------
    def _ask(self, prompt: str, wait_sec: int) -> dict:
        t0 = time.time()
        res = {"ai": self.ai, "name": self.cfg["name"], "success": False,
               "answer": "", "error": "", "elapsed": 0}
        try:
            self._ensure_browser()
            page = self._page
            # 复用会话时，导航回首页开一轮"干净"的新问答，避免串上文
            try:
                engine._goto_with_retry(page, self.cfg["url"], timeout_ms=40000)
                time.sleep(1.5)
            except Exception:
                pass
            engine._prepare_page(page, self.ai)

            if engine._login_required(page):
                res["error"] = "登录已过期，请重新登录"
                return res
            box = engine._find_first(page, self.cfg["input_selectors"], timeout_ms=12000)
            if not box:
                res["error"] = (
                    "登录已过期，请重新登录"
                    if engine._login_required(page)
                    else "未找到输入框（可能未登录或页面改版）"
                )
                return res
            box.click(force=True, timeout=5000)
            time.sleep(0.4)
            baseline = engine._answer_candidates(page, self.cfg["answer_selectors"])
            baseline_url = page.url
            engine._submit_prompt(page, box, prompt)
            if engine._handle_post_submit(page, self.ai):
                box = engine._find_first(
                    page, self.cfg["input_selectors"], timeout_ms=8000
                )
                if box:
                    box.click(force=True, timeout=5000)
                    engine._submit_prompt(page, box, prompt)
            time.sleep(1.0)
            if engine._login_required(page):
                res["error"] = "登录已过期，请重新登录"
                return res

            answer = engine._wait_answer(
                page, self.cfg["answer_selectors"], wait_sec, baseline, baseline_url
            )
            res["answer"] = answer
            res["answer_url"] = page.url
            res["sources"] = engine._extract_sources(
                page, self.cfg["answer_selectors"], answer
            )
            res["success"] = engine.is_meaningful_answer(answer, prompt)
            if not res["success"]:
                res["error"] = (
                    "厂商网页生成了空内容，请稍后重试或配置官方 API"
                    if engine._empty_response_detected(page)
                    else "回答为空、超时或仅抓到网页无效文字"
                )
        except Exception as e:
            res["error"] = f"{type(e).__name__}: {e}"
            # 出错时销毁浏览器，下次重建（避免坏页面卡死）
            self._teardown()
        res["elapsed"] = round(time.time() - t0, 1)
        return res

    # ---------- 主循环 ----------
    def run(self):
        while not self._stop:
            try:
                job = self.inbox.get(timeout=30)
            except queue.Empty:
                # 空闲超时回收浏览器
                if self._page is not None and (time.time() - self._last_used) > IDLE_TIMEOUT:
                    self._teardown()
                continue
            kind, payload, reply_q = job
            if kind == "ask":
                self.state = "busy"
                out = self._ask(payload["prompt"], payload.get("wait", 60))
                self._last_used = time.time()
                self.state = "ready" if self._page is not None else "idle"
                reply_q.put(out)
            elif kind == "release":
                self._teardown()
                reply_q.put({"ai": self.ai, "released": True})


class WorkerPool:
    def __init__(self):
        self.workers = {}
        for ai in engine.WEB_AIS:
            w = AIWorker(ai)
            w.start()
            self.workers[ai] = w

    def ask(self, ai: str, prompt: str, wait_sec: int) -> dict:
        if ai not in self.workers:
            return {"ai": ai, "success": False, "error": "未知AI"}
        reply_q = queue.Queue()
        self.workers[ai].inbox.put(("ask", {"prompt": prompt, "wait": wait_sec}, reply_q))
        try:
            return reply_q.get(timeout=wait_sec + 60)
        except queue.Empty:
            return {"ai": ai, "success": False, "error": "worker超时"}

    def release(self, ai: str) -> dict:
        if ai not in self.workers:
            return {"ai": ai, "released": False, "error": "未知AI"}
        reply_q = queue.Queue()
        self.workers[ai].inbox.put(("release", {}, reply_q))
        try:
            return reply_q.get(timeout=30)
        except queue.Empty:
            return {"ai": ai, "released": False, "error": "释放超时"}

    def health(self):
        return {ai: w.state for ai, w in self.workers.items()}


POOL = None


class BrainstormHTTPServer(ThreadingHTTPServer):
    """风暴 AI 本地服务：允许快速重启，但同一时刻只允许一个实例监听。"""

    allow_reuse_address = True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # 静音

    def _send(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw or b"{}")
        except Exception:
            return {}

    def do_GET(self):
        if self.path == "/health":
            self._send({"ok": True, "workers": POOL.health()})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        body = self._read_json()
        if self.path == "/ask":
            ai = body.get("ai", "")
            prompt = body.get("prompt", "")
            wait_sec = int(body.get("wait", 60))
            if not ai or not prompt:
                self._send({"success": False, "error": "缺少 ai 或 prompt"}, 400)
                return
            self._send(POOL.ask(ai, prompt, wait_sec))
        elif self.path == "/release":
            ai = body.get("ai", "")
            self._send(POOL.release(ai))
        else:
            self._send({"error": "not found"}, 404)


def main():
    global POOL
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = ap.parse_args()

    # 必须先抢监听端口，再创建 worker。并发启动的失败进程不应创建整套线程池，
    # 更不应在日志里刷 OSError(Errno 48) traceback。
    try:
        srv = BrainstormHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as e:
        import errno as _errno
        if e.errno in (_errno.EADDRINUSE, 48):
            print(
                f"ℹ️ 端口 {args.port} 已被占用，另一个 daemon 已在运行，本进程退出。",
                flush=True,
            )
            return
        raise
    POOL = WorkerPool()
    print(f"🌩️ 风暴AI 常驻浏览器池 daemon 启动于 127.0.0.1:{args.port}", flush=True)
    print(f"   web worker: {list(engine.WEB_AIS)}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
