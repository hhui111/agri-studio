import asyncio
import argparse
import base64
import hashlib
import json
import os
import random
import sys
import tempfile
import urllib.request
from pathlib import Path
from playwright.async_api import async_playwright

from prompt_text_policy import enforce_chinese_people, normalize_visual_prompt

import ssl
import subprocess

# 解决 Mac 环境下 Python 证书验证失败的问题
try:
    ssl._create_default_https_context = ssl._create_unverified_context
except:
    pass

async def random_sleep(min_s=2, max_s=5):
    await asyncio.sleep(random.uniform(min_s, max_s))


def resolve_grok_browser_executable():
    """Prefer the signed system Chrome on macOS; fall back to Playwright Chromium."""
    configured = os.getenv("GROK_BROWSER_EXECUTABLE", "").strip()
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
        raise RuntimeError(f"GROK_BROWSER_EXECUTABLE 不可执行: {candidate}")

    system_chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if sys.platform == "darwin" and system_chrome.is_file() and os.access(system_chrome, os.X_OK):
        return str(system_chrome)
    return None


def save_data_url(source, target_path):
    """Decode a base64 data URL to disk and return the number of bytes written."""
    if not isinstance(source, str) or not source.startswith("data:"):
        return 0
    try:
        header, encoded = source.split(",", 1)
        if ";base64" not in header.lower():
            return 0
        content = base64.b64decode(encoded, validate=True)
        if not content:
            return 0
        Path(target_path).write_bytes(content)
        return len(content)
    except (ValueError, OSError):
        return 0


def find_scene_image(output_dir, scene_number):
    """Return the exact selected image for a scene, then a deterministic ComfyUI fallback."""
    output_dir = Path(output_dir)
    selected = output_dir / f"scene_{scene_number:02d}_selected.jpg"
    if selected.is_file():
        return selected
    matches = sorted(
        path for path in output_dir.glob(f"scene_{scene_number:02d}_*")
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        and "candidate_" not in path.name
    )
    return matches[0] if matches else None


def parse_best_candidate_index(content, candidate_count):
    """Parse a VLM's one-based best_index and return a zero-based candidate index."""
    try:
        cleaned = str(content or "").strip().replace("```json", "").replace("```", "").strip()
        payload = json.loads(cleaned)
        one_based = int(payload.get("best_index"))
        if 1 <= one_based <= int(candidate_count):
            return one_based - 1
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    return None


def _local_candidate_quality(path):
    """No-network fallback: reject blank/soft images and prefer a clear, well-exposed candidate."""
    try:
        from PIL import Image, ImageFilter, ImageStat

        with Image.open(path) as image:
            rgb = image.convert("RGB")
            gray = rgb.convert("L")
            mean = ImageStat.Stat(gray).mean[0]
            contrast = ImageStat.Stat(gray).stddev[0]
            edge_mean = ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).mean[0]
            exposure = max(0.0, 100.0 - abs(mean - 128.0) * 0.78)
            detail = min(100.0, contrast * 1.7 + edge_mean * 2.2)
            resolution = min(100.0, (rgb.width * rgb.height) / (720 * 1280) * 100.0)
            return round(exposure * 0.35 + detail * 0.5 + resolution * 0.15, 2)
    except Exception:
        return 0.0


def select_best_scene_candidate(candidate_paths, prompt):
    """Select the candidate most aligned with the scene prompt using one comparative VLM call."""
    paths = [Path(path) for path in candidate_paths if Path(path).is_file()]
    if len(paths) != 4:
        raise RuntimeError(f"Grok 候选图必须正好4张，实际 {len(paths)} 张")

    cli_base = os.getenv("CLIPROXYAPI_BASE_URL", "http://127.0.0.1:8317/v1").rstrip("/")
    cli_key_file = Path.home() / ".cli-proxy-api" / "client-api-key.txt"
    cli_key = os.getenv("CLIPROXYAPI_KEY", "")
    if not cli_key and cli_key_file.exists():
        try:
            cli_key = cli_key_file.read_text(encoding="utf-8").strip()
        except Exception:
            cli_key = ""

    base_url = (
        os.getenv("GROK_SELECTOR_BASE_URL")
        or cli_base
        or os.getenv("AI_MEDIA_OPENAI_BASE_URL")
        or ""
    ).rstrip("/")
    api_key = cli_key or os.getenv("ARK_VISION_API_KEY") or os.getenv("ARK_API_KEY") or ""
    model = (
        os.getenv("GROK_SELECTOR_MODEL")
        or os.getenv("CLIAPI_VISION_MODEL")
        or os.getenv("CLIAPI_MODEL")
        or "gemini-3.8-flash-tiered"
    )
    vlm_error = ""

    if base_url and api_key:
        try:
            selector_prompt = f"""你是农业短视频分镜选图导演。下面4张图由同一个分镜提示词生成，请只选最切合主题且最适合继续图生视频的一张。

分镜提示词：{prompt[:1200]}

优先级：1.主体和农业场景与提示词准确一致；2.若有人物，必须是自然真实的中国东亚面孔，严禁欧美白人、西方面孔、混血网红脸或金发碧眼；3.人物、作物、手部自然无畸形；4.无清晰可辨识或乱码文字、无水印，合同/文件/证件/牌匾/屏幕等载体可保留自然排版纹理但必须远景或虚焦，不能是纯空白；5.9:16构图适合短视频；6.画面清晰、真实、可继续做自然微动。
严格返回JSON，不要Markdown：{{"best_index":1到4的整数,"scores":[四个0到100分],"reason":"选择理由"}}"""
            content = [{"type": "text", "text": selector_prompt}]
            for path in paths:
                encoded = base64.b64encode(path.read_bytes()).decode("ascii")
                content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}})
            payload = {
                "model": model,
                "messages": [{"role": "user", "content": content}],
                "max_tokens": 500,
                "temperature": 0,
            }
            request = urllib.request.Request(
                f"{base_url}/chat/completions",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            )
            with urllib.request.urlopen(request, timeout=60, context=ssl._create_unverified_context()) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
            raw_content = response_payload["choices"][0]["message"]["content"]
            best_index = parse_best_candidate_index(raw_content, len(paths))
            if best_index is not None:
                parsed = json.loads(str(raw_content).strip().replace("```json", "").replace("```", "").strip())
                return best_index, {
                    "method": "vlm_theme_match",
                    "model": model,
                    "scores": parsed.get("scores") or [],
                    "reason": parsed.get("reason") or "VLM按主题匹配选出",
                }
            vlm_error = "视觉模型未返回有效 best_index"
        except Exception as error:
            vlm_error = str(error)[:240]

    local_scores = [_local_candidate_quality(path) for path in paths]
    best_index = max(range(len(paths)), key=lambda index: local_scores[index])
    return best_index, {
        "method": "local_quality_fallback",
        "model": "local_pillow",
        "scores": local_scores,
        "reason": "视觉模型不可用，按清晰度、曝光、细节和分辨率选择",
        "vlm_error": vlm_error or "视觉模型配置缺失",
    }


async def reset_imagine_home(page, scene_number):
    """Return to a clean Grok Imagine home before uploading the next selected scene image."""
    print(f"   🏠 分镜 {scene_number}：返回 Grok Imagine 主页，清空上一分镜状态...")
    await page.goto("https://grok.com/imagine", wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_selector(
        'div.tiptap.ProseMirror, textarea, [contenteditable="true"]',
        timeout=30000,
        state="visible",
    )
    await asyncio.sleep(3)


async def download_media_source(page, source, target_path):
    """Download data/blob/http media and return bytes written."""
    target_path = Path(target_path)
    if source.startswith("data:"):
        return save_data_url(source, target_path)
    if source.startswith("blob:"):
        media_data = await page.evaluate('''(url) => fetch(url).then(r => r.blob()).then(b => new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onloadend = () => resolve(reader.result);
            reader.onerror = reject;
            reader.readAsDataURL(b);
        }))''', source)
        return save_data_url(media_data, target_path)
    if source.startswith("http"):
        try:
            response = await page.request.get(source)
            if response.status == 200:
                content = await response.body()
                if len(content) > 10_000:
                    target_path.write_bytes(content)
                    return len(content)
            raise RuntimeError(f"HTTP下载无效 status={response.status}")
        except Exception:
            media_data = await page.evaluate('''(url) => fetch(url).then(r => r.blob()).then(b => new Promise((resolve, reject) => {
                const reader = new FileReader();
                reader.onloadend = () => resolve(reader.result);
                reader.onerror = reject;
                reader.readAsDataURL(b);
            }))''', source)
            return save_data_url(media_data, target_path)
    return 0

async def run_grok_automation(prompts_file, out_dir=None, mode="video"):
    """Grok 自动化。mode='video' 图/文生视频，mode='image' 文生图。"""
    print(f"🚀 [Grok 自动化] 启动（模式={mode}），加载提示词: {prompts_file}")
    
    # 读取提示词文件
    with open(prompts_file, 'r', encoding='utf-8') as f:
        prompts = json.load(f)
    if not prompts:
        print("⚠️ [错误] 提示词文件为空，退出脚本。")
        return
    print(f"🎬 准备开始生成 {len(prompts)} 段视频提示词...")
    
    async with async_playwright() as p:
        ctx = None  # Initialize ctx to None
        # 登录态路径：供 finally 回写（必须在 try 外初始化）
        _active_profile_dir = ""
        _master_profile_dir = ""
        _worker_profile_dir = ""
        try:
            # 独立持久 profile 保证不与用户日常 Chrome 实例合并，并保留 Grok 登录态。
            # macOS 26 上 Playwright 自带的 unsigned "Chrome for Testing" 从 Codex
            # 服务链启动有概率触发 SIGTRAP；优先使用系统签名正式版 Chrome。
            #
            # 【登录态为何总丢 · 2026-07-25 根因】
            # 旧逻辑每次新建 pid_XXXX，登录写在临时目录，**从不回写 master**。
            # 下次任务又从过期 master 克隆 → 每次都要重新登录。
            #
            # 【修复】默认稳定目录 worker（串行共用登录态）；
            # GROK_PROFILE_ISOLATE=1 时才用 pid 隔离。浏览器关闭后回写 master/worker。
            import shutil

            base_profile_dir = os.path.expanduser("~/.openclaw/chrome-profiles/grok_imagine_chromium")
            master_profile = os.path.join(base_profile_dir, "master")
            worker_profile = os.path.join(base_profile_dir, "worker")
            isolate = os.getenv("GROK_PROFILE_ISOLATE", "0").strip() in ("1", "true", "TRUE", "yes")
            _master_profile_dir = master_profile
            _worker_profile_dir = worker_profile

            _CHROME_LOCK_NAMES = (
                "SingletonLock",
                "SingletonCookie",
                "SingletonSocket",
                "RunningChromeVersion",
            )
            _SKIP_DIR_NAMES = frozenset({
                "Cache", "Code Cache", "GPUCache", "GrShaderCache", "GraphiteDawnCache",
                "ShaderCache", "DawnCache", "DawnGraphiteCache", "BrowserMetrics",
                "Crashpad", "Safe Browsing", "component_crx_cache", "extensions_crx_cache",
            })

            def _purge_chrome_locks(dir_path: str) -> None:
                if not dir_path or not os.path.isdir(dir_path):
                    return
                for lock_name in _CHROME_LOCK_NAMES:
                    lock_file = os.path.join(dir_path, lock_name)
                    try:
                        if os.path.lexists(lock_file):
                            os.remove(lock_file)
                    except OSError:
                        pass

            def _ignore_chrome_junk(_directory, names):
                skip = set()
                for n in names:
                    if n in _CHROME_LOCK_NAMES or n.startswith("Singleton") or n in _SKIP_DIR_NAMES:
                        # 如果文件不存在，直接加入忽略列表避免拷贝报错
                        full_path = os.path.join(_directory, n)
                        if not os.path.exists(full_path):
                            skip.add(n)
                        else:
                            skip.add(n)
                return list(skip)

            def _cookies_mtime(profile: str) -> float:
                p = os.path.join(profile, "Default", "Cookies")
                try:
                    return os.path.getmtime(p) if os.path.isfile(p) else 0.0
                except OSError:
                    return 0.0

            def _clone_profile(src: str, dst: str) -> None:
                if os.path.exists(dst):
                    return
                try:
                    shutil.copytree(
                        src, dst,
                        ignore=_ignore_chrome_junk,
                        ignore_dangling_symlinks=True,
                        dirs_exist_ok=False,
                    )
                except FileExistsError:
                    pass
                except Exception as copy_ex:
                    print(f"⚠️ [profile 拷贝降级] {copy_ex}", flush=True)
                    os.makedirs(dst, exist_ok=True)
                    for root, dirs, files in os.walk(src):
                        rel = os.path.relpath(root, src)
                        target_root = dst if rel == "." else os.path.join(dst, rel)
                        os.makedirs(target_root, exist_ok=True)
                        dirs[:] = [
                            d for d in dirs
                            if d not in _CHROME_LOCK_NAMES
                            and not d.startswith("Singleton")
                            and d not in _SKIP_DIR_NAMES
                        ]
                        for name in files:
                            if name in _CHROME_LOCK_NAMES or name.startswith("Singleton"):
                                continue
                            s_path = os.path.join(root, name)
                            if not os.path.exists(s_path):
                                continue
                            d_path = os.path.join(target_root, name)
                            try:
                                if os.path.islink(s_path) and not os.path.exists(s_path):
                                    continue
                                if os.path.isfile(s_path):
                                    shutil.copy2(s_path, d_path)
                            except Exception:
                                continue
                _purge_chrome_locks(dst)

            def _freshest_seed_profile() -> str:
                candidates = []
                for name in ("worker", "master"):
                    path = os.path.join(base_profile_dir, name)
                    if os.path.isdir(path):
                        candidates.append(path)
                try:
                    for ent in os.listdir(base_profile_dir):
                        if ent.startswith("pid_"):
                            path = os.path.join(base_profile_dir, ent)
                            if os.path.isdir(path):
                                candidates.append(path)
                except OSError:
                    pass
                if not candidates:
                    return ""
                best = max(candidates, key=_cookies_mtime)
                return best if _cookies_mtime(best) > 0 else candidates[0]

            def _copy_session_files(src: str, dst: str) -> None:
                if not src or not dst or not os.path.isdir(src):
                    return
                if os.path.abspath(src) == os.path.abspath(dst):
                    return
                os.makedirs(dst, exist_ok=True)
                for rel in (
                    "Default/Cookies",
                    "Default/Cookies-journal",
                    "Default/Login Data",
                    "Default/Login Data-journal",
                    "Default/Network Persistent State",
                    "Default/Preferences",
                    "Local State",
                ):
                    s = os.path.join(src, rel)
                    d = os.path.join(dst, rel)
                    if os.path.isfile(s):
                        os.makedirs(os.path.dirname(d), exist_ok=True)
                        try:
                            shutil.copy2(s, d)
                        except Exception:
                            pass
                for rel in (
                    "Default/Local Storage",
                    "Default/Session Storage",
                    "Default/IndexedDB",
                    "Default/WebStorage",
                ):
                    s = os.path.join(src, rel)
                    d = os.path.join(dst, rel)
                    if os.path.isdir(s):
                        if os.path.exists(d):
                            shutil.rmtree(d, ignore_errors=True)
                        try:
                            shutil.copytree(s, d, ignore_dangling_symlinks=True)
                        except Exception:
                            pass
                _purge_chrome_locks(dst)

            def _cleanup_old_pid_profiles(keep: int = 3) -> None:
                try:
                    pids = []
                    for ent in os.listdir(base_profile_dir):
                        if ent.startswith("pid_"):
                            path = os.path.join(base_profile_dir, ent)
                            if os.path.isdir(path):
                                pids.append(path)
                    pids.sort(key=lambda p: os.path.getmtime(p), reverse=True)
                    for stale in pids[keep:]:
                        shutil.rmtree(stale, ignore_errors=True)
                except Exception:
                    pass

            os.makedirs(base_profile_dir, exist_ok=True)
            seed = _freshest_seed_profile()

            if isolate:
                profile_dir = os.path.join(base_profile_dir, f"pid_{os.getpid()}")
                if not os.path.exists(profile_dir):
                    if seed:
                        _clone_profile(seed, profile_dir)
                        print(
                            f"🔐 [隔离模式] 从 {os.path.basename(seed)} 克隆登录态 → {os.path.basename(profile_dir)}",
                            flush=True,
                        )
                    else:
                        os.makedirs(profile_dir, exist_ok=True)
                        print("⚠️ [首次运行] 无可用登录种子，请在弹出浏览器中登录一次 Grok", flush=True)
                else:
                    print(f"♻️ [隔离模式] 复用 {os.path.basename(profile_dir)}", flush=True)
            else:
                # 默认稳定 worker：登录一次，后续任务直接复用
                profile_dir = worker_profile
                if not os.path.isdir(profile_dir) or _cookies_mtime(profile_dir) <= 0:
                    if seed and os.path.abspath(seed) != os.path.abspath(profile_dir):
                        if os.path.isdir(profile_dir):
                            shutil.rmtree(profile_dir, ignore_errors=True)
                        _clone_profile(seed, profile_dir)
                        print(
                            f"🔐 [稳定登录] 初始化 worker ← {os.path.basename(seed)}（取最新 Cookies）",
                            flush=True,
                        )
                    else:
                        os.makedirs(profile_dir, exist_ok=True)
                        print(
                            "⚠️ [首次运行] worker 为空，请在弹出浏览器中登录一次 Grok；关闭后会自动记住",
                            flush=True,
                        )
                else:
                    if seed and _cookies_mtime(seed) > _cookies_mtime(profile_dir) + 1.0:
                        print(
                            f"🔄 [同步更新] worker 落后于 {os.path.basename(seed)}，刷新登录态...",
                            flush=True,
                        )
                        _copy_session_files(seed, profile_dir)
                    print("♻️ [稳定登录] 复用 worker profile（无需重新登录）", flush=True)

            _active_profile_dir = profile_dir
            _purge_chrome_locks(profile_dir)
            _purge_chrome_locks(master_profile)
            _purge_chrome_locks(worker_profile)
            _cleanup_old_pid_profiles(keep=3)

            browser_executable = resolve_grok_browser_executable()
            browser_name = browser_executable or "Playwright Chromium（回退）"
            print(f"🔗 [启动] Grok 专属浏览器: {browser_name}")
            print(f"🔗 [身份] 持久化专属目录: {profile_dir}")
            launch_options = dict(
                user_data_dir=profile_dir,
                headless=False,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--remote-allow-origins=*",
                ],
            )
            if browser_executable:
                launch_options["executable_path"] = browser_executable
            ctx = await p.chromium.launch_persistent_context(**launch_options)
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()


            # 访问 Grok
            print("🌐 正在打开 Grok (grok.com/imagine)...")
            await page.goto("https://grok.com/imagine", wait_until="domcontentloaded", timeout=60000)
            await asyncio.sleep(5)
            
            # 随时检查并等待登录完成
            print("🔍 正在检查网页状态 and 登录状态...")
            
            # 使用更健壮的重试机制，防止跳转期间导致误判
            for _ in range(150): # 最长允许 5 分钟的登录或页面加载时间
                try:
                    current_url = page.url.lower()

                    # 如果 URL 中有明确的登录相关词汇，或者有登录按钮，则说明还在外面
                    is_login_page = ("sign-in" in current_url or
                                     "login" in current_url or
                                     "accounts.x.ai" in current_url or
                                     await page.query_selector('button:has-text("Sign in")') or
                                     await page.query_selector('button:has-text("登录")'))

                    if is_login_page:
                        print("🔒 [等待操作] 请在浏览器中完成账号交互 (登录/验证)...")
                        await asyncio.sleep(2)
                    elif "#subscribe" in current_url:
                        print("⚠️ [会员提示] 检测到跳转至升级页面，正在尝试强制恢复到生成模式...")
                        await page.goto("https://grok.com/imagine", wait_until="domcontentloaded", timeout=30000)
                        await asyncio.sleep(5)
                    else:
                        # 尝试寻找页面的输入框来确认页面真的已经加载完毕
                        # 适配新的 Tiptap 编辑器选择器
                        textarea = await page.query_selector('div.tiptap.ProseMirror, textarea, [contenteditable="true"]')
                        if textarea:
                            print("✅ 登录检查通过/页面已加载完毕")
                            break
                        else:
                            print("⏳ [加载中] 已登录但页面仍在渲染，继续等待...")
                            await asyncio.sleep(2)
                except Exception as loop_err:
                    # 页面跳转会销毁执行上下文导致 query_selector 抛错，属正常现象，等待后重试
                    print(f"⏳ [跳转中] 页面正在导航，稍候重试... ({str(loop_err)[:60]})")
                    await asyncio.sleep(2)
            
            # 不论刚刚跳转去了哪里（有时可能回到主页聊天页面），强行返回 imagine 页面
            print("🌐 确保进入视频生成模式 (imagine)...")
            try:
                if "imagine" not in page.url.lower() or "#subscribe" in page.url.lower():
                    await page.goto("https://grok.com/imagine", wait_until="domcontentloaded", timeout=30000)
                    await asyncio.sleep(5)
            except Exception as e:
                print(f"   ⚠️ 强行重定向到 imagine 页面时超时或被拦截，继续尝试当前状态: {e}")
            
            # 特殊处理：如果页面上仍然有“升级会员”或者“订阅”的大遮罩，尝试关闭它
            try:
                close_btn = page.locator('button[aria-label="Close"]').or_(page.locator('button:has-text("Later")')).or_(page.locator('button:has-text("以后再说")'))
                if await close_btn.count() > 0:
                    print("   🔍 发现会员提示，尝试关闭...")
                    await close_btn.first.click(timeout=3000)
                    await asyncio.sleep(2)
            except: pass
            
            await asyncio.sleep(1)

            # 根据指定的输出名字决定文件夹
            if out_dir:
                output_dir = Path(out_dir)
            else:
                timestamp = int(asyncio.get_event_loop().time())
                base_name = os.environ.get("GROK_OUTPUT_NAME", f"Grok_Videos_{timestamp}")
                output_dir = Path.home() / "Desktop" / base_name
            output_dir.mkdir(parents=True, exist_ok=True)
            print(f"📁 视频将保存至: {output_dir}")
            failed_scenes = []

            for i, prompt in enumerate(prompts):
                if mode in ("video", "avatar_scene", "text_video"):
                    existing_video = output_dir / f"media_{i+1}.mp4"
                    if existing_video.is_file() and existing_video.stat().st_size > 10_000:
                        print(
                            f"⏭️ [{i+1}/{len(prompts)}] {existing_video.name} 已有有效视频，"
                            "跳过并续跑下一分镜"
                        )
                        continue
                clean_prompt = prompt
                if mode == "image":
                    # 图片模式：用 Image: 那一段（描述画面的），不用 Grok_Pos（那是描述动画/镜头运动的）
                    # 双兼容：新格式 Image:/Image_Neg:，旧存量 ComfyUI:/ComfyUI_Neg:
                    if "Image:" in prompt or "ComfyUI:" in prompt:
                        parts = prompt.split("|")
                        for part in parts:
                            if "Image:" in part and "Image_Neg:" not in part:
                                clean_prompt = part.replace("Image:", "").strip()
                                break
                            if "ComfyUI:" in part and "ComfyUI_Neg:" not in part:
                                clean_prompt = part.replace("ComfyUI:", "").strip()
                                break
                    clean_prompt = normalize_visual_prompt(clean_prompt)
                elif mode == "text_video":
                    # 纯文生视频（B 路径）：没有参考图。
                    # 【辉哥 2026-07-24】优先用 LLM 专为文生视频写的 TextVideo: 段（完整动态场景，
                    # 主体+动作+运镜+写实约束一体），语义最贴合；缺失时才回退到 ComfyUI 画面段 + Grok 运镜重组。
                    realism = ("真实电影级纪录片摄影，真人实拍质感，写实自然的肤质、发丝、布料与光影，"
                               "浅景深真实虚化，杜绝一切动画、卡通、3D 渲染、插画、游戏 CG、AI 塑料感与磨皮网红滤镜")
                    money_guard = ("画面中若出现钞票、现金、票据、证件、合同、标牌，其上的文字与数字一律保持虚焦、"
                                   "斜侧或局部遮挡而不可辨识，绝不强调或渲染任何具体面额、金额与编号")
                    tv_seg = ""
                    if "TextVideo:" in prompt:
                        for part in prompt.split("|"):
                            if "TextVideo:" in part:
                                tv_seg = part.replace("TextVideo:", "").strip()
                                break
                    if tv_seg:
                        # 首选：LLM 原生文生视频提示词
                        clean_prompt = f"9:16 竖屏。{normalize_visual_prompt(tv_seg)}。{realism}。{money_guard}。"
                    else:
                        # 回退：用 Image 画面描述段（含主体/景别/光位/props），
                        # 严禁用 Grok_Pos「动画化这张照片…」——那是图生视频运镜指令，无画面锚点会让 Grok
                        # 凭空乱画（卡通脸、AI 感、钞票面值错乱）。参照豆包文生视频规范：画面主体 + 写实约束 + 运镜。
                        scene_desc = ""
                        if "Image:" in prompt or "ComfyUI:" in prompt:
                            for part in prompt.split("|"):
                                if "Image:" in part and "Image_Neg:" not in part:
                                    scene_desc = part.replace("Image:", "").strip()
                                    break
                                if "ComfyUI:" in part and "ComfyUI_Neg:" not in part:
                                    scene_desc = part.replace("ComfyUI:", "").strip()
                                    break
                        if not scene_desc:
                            scene_desc = prompt.split("|")[0].strip()
                        scene_desc = normalize_visual_prompt(scene_desc)
                        # 从 Grok_Pos 段仅抽运镜动作（去掉"动画化这张照片"这种诱导卡通/图生的措辞）
                        camera = ""
                        if "Grok_Pos:" in prompt:
                            for part in prompt.split("|"):
                                if "Grok_Pos:" in part:
                                    camera = (part.replace("Grok_Pos:", "")
                                              .replace("动画化这张照片：", "")
                                              .replace("动画化这张照片:", "")
                                              .replace("动画化这张照片", "").strip())
                                    break
                        camera = camera or ("机位固定不动，主体做肉眼明显、持续贯穿全程的自然运动——活物则明显摇曳起伏/眨眼说话点头/手势持续摆动/衣角发丝飘动，"
                                            "死物则靠环境明显活起来（光影游移、丁达尔光束缓慢扫过、尘埃微粒漂浮闪烁、边缘被风吹动、反光流动，至少两种叠加），画面一眼可见是动态视频，不是静止图片")
                        clean_prompt = f"9:16 竖屏。{scene_desc}。{camera}。{realism}。{money_guard}。"
                else:
                    # 图生视频：用 Grok_Pos: 那一段（描述动画/镜头的）
                    if "Grok_Pos:" in prompt or "Grok:" in prompt:
                        parts = prompt.split("|")
                        for part in parts:
                            if "Grok_Pos:" in part or "Grok:" in part:
                                clean_prompt = part.replace("Grok_Pos:", "").replace("Grok:", "").strip()
                                break
                # 所有 Grok 生成模式统一兜底：无人物时不加人；有人时锁定真实中国东亚人物，
                # 防止模型把“中国乡村”理解成泛化国际农业场景并自动生成欧美脸。
                clean_prompt = enforce_chinese_people(clean_prompt)
                mode_emoji = "🎨" if mode == "image" else "🎬"
                print(f"{mode_emoji} [{i+1}/{len(prompts)}] 正在生成: {clean_prompt[:40]}...")
                
                try:
                    # 视频必须从干净主页开始，确保上一分镜的上传图/生成结果不会污染下一分镜。
                    img_path = None
                    ref_images = []  # avatar_scene 模式：多张参考图（实景 + 主播三视图）
                    if mode == "video" and output_dir:
                        await reset_imagine_home(page, i + 1)
                        img_path = find_scene_image(output_dir, i + 1)
                        expected_selected = output_dir / f"scene_{i+1:02d}_selected.jpg"
                        if not expected_selected.is_file() or img_path != expected_selected:
                            raise RuntimeError(f"分镜 {i+1} 缺少固定优选图 {expected_selected.name}，禁止生成视频")
                    elif mode == "avatar_scene":
                        # 主播实景口播模式：从干净主页开始，上传多张参考图（实景+主播三视图）
                        await reset_imagine_home(page, i + 1)
                        refs_file = output_dir / "_refs.json"
                        if refs_file.is_file():
                            try:
                                ref_images = [p for p in json.loads(refs_file.read_text("utf-8"))
                                              if p and Path(p).is_file()]
                            except Exception:
                                ref_images = []
                        if not ref_images:
                            raise RuntimeError("avatar_scene 模式缺少参考图（_refs.json 为空或文件不存在）")
                        ref_images = ref_images[:7]  # Grok 网页一次最多 7 张
                    elif mode == "text_video" and output_dir:
                        # 纯文生视频：从干净主页开始，不上传任何参考图，直接文本→视频
                        await reset_imagine_home(page, i + 1)

                    # 寻找输入框 (针对 grok.com 的新 Tiptap 编辑器)
                    textarea = await page.wait_for_selector('div.tiptap.ProseMirror, textarea, [contenteditable="true"]', timeout=30000)

                    if img_path:
                        try:
                            print(f"   📤 [Grok 自动化] 发现对应配图，准备上传: {img_path.name}")
                            file_input = page.locator('input[type="file"]')
                            if await file_input.count() > 0:
                                await file_input.first.set_input_files(str(img_path))
                                await asyncio.sleep(4) # 等待上传处理
                                print(f"   📤 [映射确认] 分镜 {i+1} 只上传 {img_path.name} → media_{i+1}.mp4")
                            else:
                                raise RuntimeError("未找到 input[type='file'] 上传入口")
                        except Exception as upload_err:
                            raise RuntimeError(f"分镜 {i+1} 图片上传失败: {upload_err}") from upload_err
                    elif ref_images:
                        try:
                            names = "、".join(Path(p).name for p in ref_images)
                            print(f"   📤 [主播实景] 一次上传 {len(ref_images)} 张参考图: {names}")
                            file_input = page.locator('input[type="file"]')
                            if await file_input.count() > 0:
                                # Grok 支持一次选多张：set_input_files 传列表
                                await file_input.first.set_input_files([str(p) for p in ref_images])
                                await asyncio.sleep(6)  # 多图上传处理更久
                                print(f"   📤 [映射确认] {len(ref_images)} 张参考图已上传 → media_{i+1}.mp4")
                            else:
                                raise RuntimeError("未找到 input[type='file'] 上传入口")
                        except Exception as upload_err:
                            raise RuntimeError(f"主播实景多图上传失败: {upload_err}") from upload_err
                    
                    # 检查是否为会员页面，如果是则点击“取消”或“以后再说”
                    try:
                        later_btn = page.locator('button:has-text("以后再说")').or_(page.locator('button:has-text("Maybe later")')).or_(page.locator('button[aria-label="Close"]'))
                        if await later_btn.count() > 0:
                            print("   👋 正在关闭会员升级弹窗...")
                            await later_btn.first.click(timeout=3000)
                            await asyncio.sleep(1)
                    except: pass

                    # 切模式：根据 mode 切"图片"或"视频"
                    try:
                        target_label = "图片" if mode == "image" else "视频"
                        target_en = "Image" if mode == "image" else "Video"
                        print(f"   🎥 检查并确保处于'{target_label}'生成模式...")
                        mode_btn = page.locator(f'button:has-text("{target_label}")').or_(page.locator(f'button:has-text("{target_en}")'))
                        if await mode_btn.count() > 0:
                            is_active = await mode_btn.last.evaluate("el => el.classList.contains('text-primary')")
                            if not is_active:
                                await mode_btn.last.click(timeout=5000)
                                await asyncio.sleep(2)
                    except Exception as e:
                        print(f"   ⚠️ 切换 {mode} 模式失败或状态未知: {e}")

                    # 确保 720p 和 10s 选中 (画质与时长优先)
                    # 【重要】不能只点一次就走：Grok 页面对快速点击有节流，
                    # 需要点完后校验是否真的高亮，否则重试。
                    # 【2026-07-25】UI class 常变导致 is_active 误判 → 旧逻辑 raise 整段失败。
                    # 视频模式改为 best-effort：尽量点选，未确认也继续生成（否则 2/3 成功也会被 1 段设置失败拖死）。
                    async def _find_setting_btn(setting_text: str):
                        # 兼容 720p / 720P / 10s / 10S / 含空格等
                        variants = [
                            setting_text,
                            setting_text.lower(),
                            setting_text.upper(),
                            setting_text.replace(" ", ""),
                        ]
                        if setting_text.lower() == "720p":
                            variants += ["720P", "720 p", "720"]
                        if setting_text.lower() == "10s":
                            variants += ["10S", "10 s", "10秒", "10 秒"]
                        seen = set()
                        for label in variants:
                            if not label or label in seen:
                                continue
                            seen.add(label)
                            loc = page.locator(f'button:has-text("{label}")')
                            try:
                                n = await loc.count()
                            except Exception:
                                n = 0
                            if n > 0:
                                return loc.last
                        return None

                    async def _ensure_selected(setting_text, max_retry=3):
                        for attempt in range(max_retry):
                            btn = await _find_setting_btn(setting_text)
                            if btn is None:
                                print(f"   ⚠️ 未找到选项 [{setting_text}]，跳过")
                                return False
                            # 通过多种 class/属性判断是否选中（Grok UI 经常改 class）
                            is_active = await btn.evaluate("""el => {
                                const cls = (el.className || '') + ' ' + (el.getAttribute('class') || '');
                                const state = el.getAttribute('data-state') || '';
                                const ariaPressed = el.getAttribute('aria-pressed') || '';
                                const ariaChecked = el.getAttribute('aria-checked');
                                const ariaSelected = el.getAttribute('aria-selected');
                                if (ariaChecked !== null) return ariaChecked === 'true';
                                if (ariaSelected !== null) return ariaSelected === 'true';
                                if (el.getAttribute('data-selected') === 'true') return true;
                                if (el.getAttribute('data-active') === 'true') return true;
                                // 选中态常带更高对比度 / ring / solid border
                                const style = window.getComputedStyle(el);
                                const fw = parseInt(style.fontWeight || '400', 10);
                                if (fw >= 600) return true;
                                const tokens = cls.split(/\\s+/);
                                return tokens.some(t =>
                                    /primary|accent|selected|active|checked|bg-fg|ring|solid/i.test(t)
                                ) || state === 'active' || state === 'on' || ariaPressed === 'true';
                            }""")
                            if is_active:
                                print(f"   ✅ [{setting_text}] 已选中")
                                return True
                            print(f"   📐 点击 [{setting_text}] (第 {attempt+1} 次)...")
                            try:
                                await btn.click(timeout=3000)
                            except Exception as e:
                                print(f"   ⚠️ 点击 [{setting_text}] 出错: {e}")
                            await asyncio.sleep(1.2)
                        print(f"   ⚠️ [{setting_text}] 多次尝试后仍未确认选中（可能是 UI 类名变化，继续走后续流程）")
                        return False

                    try:
                        if mode == "image":
                            # 图片模式：尽量选"质量"档；未确认也不整段失败（仍可能生成）
                            if not await _ensure_selected("质量"):
                                print("   ⚠️ 未能确认 Grok 图片质量档，按当前 UI 默认继续")
                        else:
                            # 视频模式：尽量 720p + 10s；未确认也继续（避免整段失败）
                            resolution_ok = await _ensure_selected("720p")
                            duration_ok = await _ensure_selected("10s")
                            if not resolution_ok or not duration_ok:
                                print(
                                    f"   ⚠️ 未能完整确认 720p/10s（res={resolution_ok}, dur={duration_ok}），"
                                    "按当前 UI 默认继续生成，不中断本分镜"
                                )
                    except Exception as e:
                        # 设置流程异常不再 raise：继续输入提示词生成
                        print(f"   ⚠️ 分辨率/时长/画质设置流程异常（已忽略，继续生成）: {e}")

                    # 检查比例 (9:16)
                    try:
                        print("   📐 检查比例 (9:16)...", flush=True)
                        ratio_btn = page.locator('button[aria-label="宽高比"]').or_(page.locator('button[aria-label="Aspect Ratio"]'))
                        if await ratio_btn.count() > 0:
                            current_ratio = await ratio_btn.inner_text()
                            if "9:16" not in current_ratio:
                                await ratio_btn.click(timeout=3000)
                                await asyncio.sleep(1)
                                item_916 = page.locator('div[role="menuitem"]:has-text("9:16")')
                                if await item_916.count() > 0:
                                    await item_916.first.click(timeout=3000)
                                    await asyncio.sleep(1)
                        else:
                            # 兜底旧逻辑
                            ratio_btn_old = page.locator('button:has-text("9:16")').or_(page.locator('button:has-text("2:3")'))
                            if await ratio_btn_old.count() > 0:
                                await ratio_btn_old.last.click(timeout=3000)
                                await asyncio.sleep(1)
                    except: pass

                    print(f"   ⌨️ 正在输入提示词 (约 {len(prompt)} 个字符)...", flush=True)
                    # 针对 Tiptap 编辑器的特殊处理：点击 -> 清空 -> 模拟打字
                    # 【重要】上传图片/切模式/设参数后页面会重渲染，之前抓的 textarea 引用已失效，
                    # 这里必须重新定位一次输入框，否则会报 "Element is not attached to the DOM"。
                    try:
                        textarea = await page.wait_for_selector(
                            'div.tiptap.ProseMirror, textarea, [contenteditable="true"]',
                            timeout=15000, state="visible"
                        )
                        await textarea.click()
                    except Exception:
                        # 兜底：直接用 locator 点最后一个可见输入框
                        await page.locator('div.tiptap.ProseMirror, textarea, [contenteditable="true"]').last.click(timeout=10000)
                    # 清除旧内容 (Cmd+A -> Backspace)
                    await page.keyboard.down("Meta")
                    await page.keyboard.press("a")
                    await page.keyboard.up("Meta")
                    await page.keyboard.press("Backspace")
                    await asyncio.sleep(1)
                    
                    # 模拟打字 (因为直接 fill 有时由于 TipTap 的渲染机制导致提交时文案变为空)
                    await page.keyboard.type(clean_prompt, delay=2) 
                    await asyncio.sleep(2)
                    
                    # 【关键】提交前先记录页面上已有的 video/img src 作为基线，
                    # 之后等待/下载时只认"新出现的、不在基线里的"元素，避免误取旧素材（如首页探索区、历史记录）。
                    baseline_srcs = await page.evaluate('''() => {
                        const vids = Array.from(document.querySelectorAll('video')).map(v => v.src || '');
                        const imgs = Array.from(document.querySelectorAll('img')).map(i => i.src || '');
                        return [...vids, ...imgs].filter(s => s.length > 0);
                    }''')
                    print(f"   📌 已记录基线素材数: {len(baseline_srcs)} 条（本次只认新出现的）")

                    # 尝试多种方式点击发送按钮 (Grok 的发送按钮通常包含向上箭头 SVG)
                    submitted = False
                    try:
                        print("   🚀 尝试点击发送按钮 (上箭头)...", flush=True)
                        # 方案 A: 优先使用 aria-label
                        submit_selectors = [
                            'button[aria-label="提交"]',
                            'button[aria-label="Submit"]',
                            'button[aria-label*="Grok"]',
                            'button:has(svg path[d*="M6 11L12 5"])', # 匹配上箭头 SVG
                            'button:has(svg):not([aria-haspopup])', 
                            'button'
                        ]
                        for sel in submit_selectors:
                            btn = page.locator(sel).last
                            if await btn.is_visible() and await btn.is_enabled():
                                await btn.click(timeout=3000)
                                submitted = True
                                print(f"   ✅ 通过选择器 [{sel}] 点击发送成功", flush=True)
                                break
                    except: pass

                    if not submitted:
                        try:
                            print("   ⌨️ 尝试键盘快捷键提交 (Cmd+Enter)...", flush=True)
                            await page.keyboard.press("Meta+Enter") # Mac 常用
                            await asyncio.sleep(1)
                            await page.keyboard.press("Control+Enter") # 通用
                            submitted = True
                        except: pass
                    
                    if not submitted:
                        print("   ⌨️ 兜底方案：直接按 Enter", flush=True)
                        await page.keyboard.press("Enter")
                    
                    # 等待生成
                    wait_desc = "图片渲染 (预计需 30-60s)" if mode == "image" else "视频渲染 (预计需 1-3 分钟)"
                    print(f"   ⏳ 等待 AI 响应与{wait_desc}...", flush=True)

                    # 寻找新生成的媒体元素
                    media_found = False
                    max_attempts = 18 if mode == "image" else 30  # 图片模式最长等 3 分钟；视频 5 分钟
                    for attempt in range(max_attempts):
                        await asyncio.sleep(10)

                        # 【关键】只认基线之外的新素材
                        media_info = await page.evaluate('''(args) => {
                            const baseline = args.baseline;
                            const wantMode = args.mode;
                            const baselineSet = new Set(baseline);
                            if (wantMode === 'video') {
                                const videos = Array.from(document.querySelectorAll('video'));
                                for (const v of videos) {
                                    if (v.src && !baselineSet.has(v.src) && v.videoWidth > 100) {
                                        return { type: 'video', src: v.src };
                                    }
                                }
                            }
                            if (wantMode === 'image') {
                                const imgs = Array.from(document.querySelectorAll('img'));
                                const generated = imgs.filter(i => i.src && !baselineSet.has(i.src)
                                    && i.naturalWidth > 200 && i.naturalHeight > 200);
                                if (generated.length >= 4) {
                                    return { type: 'image', count: generated.length };
                                }
                            }
                            return null;
                        }''', {"baseline": baseline_srcs, "mode": ("video" if mode in ("avatar_scene", "text_video") else mode)})

                        if media_info:
                            print(f"   ✅ 检测到本次新生成媒体: {media_info['type']}")
                            media_found = True
                            break

                        if (attempt + 1) % 6 == 0:
                            print(f"   ⏳ 已等待 {(attempt+1)*10}s，继续生成中...")

                    if not media_found:
                        print(f"   ⚠️ 未发现具体媒体内容，可能是生成失败或由于网络原因在阻塞。保存截图并跳过...")
                        await page.screenshot(path=str(output_dir / f"timeout_state_{i+1}.png"))
                        failed_scenes.append(i + 1)
                        continue
                    
                    if mode == "image":
                        new_img_srcs = await page.evaluate('''(baseline) => {
                            const baselineSet = new Set(baseline);
                            const imgs = Array.from(document.querySelectorAll('img'));
                            return imgs.filter(i => i.src && !baselineSet.has(i.src)
                                                          && i.naturalWidth > 200 && i.naturalHeight > 200)
                                       .map(i => i.src).slice(0, 4);
                        }''', baseline_srcs)
                        if len(new_img_srcs) != 4:
                            raise RuntimeError(f"分镜 {i+1} 必须等齐4张候选图，实际 {len(new_img_srcs)} 张")
                        print(f"   📸 分镜 {i+1} 的4张候选图已全部生成，开始主题匹配优选...")
                        with tempfile.TemporaryDirectory(prefix=f"grok_scene_{i+1:02d}_") as tmp_dir:
                            candidate_paths = []
                            for candidate_idx, src in enumerate(new_img_srcs, 1):
                                candidate_path = Path(tmp_dir) / f"candidate_{candidate_idx}.jpg"
                                written = await download_media_source(page, src, candidate_path)
                                if written <= 10_000:
                                    raise RuntimeError(f"分镜 {i+1} 候选图 {candidate_idx} 下载失败")
                                candidate_paths.append(candidate_path)
                            selected_index, selection = select_best_scene_candidate(candidate_paths, clean_prompt)
                            selected_path = output_dir / f"scene_{i+1:02d}_selected.jpg"
                            selected_path.write_bytes(candidate_paths[selected_index].read_bytes())
                            selection.update({
                                "scene_number": i + 1,
                                "selected_candidate": selected_index + 1,
                                "selected_file": selected_path.name,
                                "prompt_sha256": hashlib.sha256(clean_prompt.encode("utf-8")).hexdigest(),
                            })
                            (output_dir / f"scene_{i+1:02d}_selection.json").write_text(
                                json.dumps(selection, ensure_ascii=False, indent=2), "utf-8"
                            )
                        print(
                            f"   ✅ [分镜绑定] 分镜 {i+1} 优选候选 {selected_index+1}/4 → "
                            f"{selected_path.name}（{selection['method']}）"
                        )
                    else:
                        media_src = await page.evaluate('''(baseline) => {
                            const baselineSet = new Set(baseline);
                            const videos = Array.from(document.querySelectorAll('video'));
                            const generated = videos.filter(v => v.src && v.src.length > 0
                                && !baselineSet.has(v.src) && v.videoWidth > 100);
                            return generated.length ? generated[generated.length - 1].src : '';
                        }''', baseline_srcs)
                        if not media_src:
                            raise RuntimeError(f"分镜 {i+1} 未找到新生成视频")
                        video_path = output_dir / f"media_{i+1}.mp4"
                        written = await download_media_source(page, media_src, video_path)
                        if written <= 10_000:
                            raise RuntimeError(f"分镜 {i+1} 视频下载失败")
                        print(f"   ✅ [下载完成] 分镜 {i+1} → {video_path.name} ({written/1024:.1f} KB)")

                    await random_sleep(5, 10) # 间歇

                except Exception as e:
                    failed_scenes.append(i + 1)
                    print(f"❌ [分镜 {i+1} 失败] {clean_prompt[:40]}...: {e}")
                    await asyncio.sleep(2)

            unit = "张图片" if mode == "image" else "段视频"
            if failed_scenes:
                print(f"❌ [任务未完成] 失败分镜: {sorted(set(failed_scenes))}")
                return False
            print(f"🏁 [全量完成] {len(prompts)} {unit}生成任务结束。")
            
            # 自动下载已经完成，无需额外占用浏览器一分钟。
            print("⏳ 自动下载完成，浏览器即将关闭...")
            await asyncio.sleep(2)
            return True
            
        except Exception as e:
            print(f"❌ [错误] 自动化中断: {e}")
            if ctx is None and out_dir:
                try:
                    marker = Path(out_dir) / "BROWSER_START_FAILED"
                    marker.parent.mkdir(parents=True, exist_ok=True)
                    marker.write_text(str(e)[:2000], "utf-8")
                except OSError:
                    pass
            await asyncio.sleep(2)
            return False
        finally:
            if ctx:
                try:
                    await ctx.close()
                    print("💀 浏览器进程已关闭。")
                except Exception as close_ex:
                    print(f"⚠️ 关闭浏览器异常: {close_ex}")
                # 给 Chrome 一点时间把 Cookies 刷到磁盘
                await asyncio.sleep(1.5)
            # 无论成功失败：把本次登录态写回 master / worker，避免下次再登录
            try:
                import shutil as _shutil
                active = _active_profile_dir
                master = _master_profile_dir
                worker = _worker_profile_dir
                if not active or not os.path.isdir(active):
                    pass
                else:
                    def _purge(dir_path):
                        for n in ("SingletonLock", "SingletonCookie", "SingletonSocket", "RunningChromeVersion"):
                            p = os.path.join(dir_path, n)
                            try:
                                if os.path.lexists(p):
                                    os.remove(p)
                            except OSError:
                                pass

                    def _copy_sess(src, dst):
                        if not src or not dst or os.path.abspath(src) == os.path.abspath(dst):
                            return
                        os.makedirs(dst, exist_ok=True)
                        for rel in (
                            "Default/Cookies",
                            "Default/Cookies-journal",
                            "Default/Login Data",
                            "Default/Login Data-journal",
                            "Default/Network Persistent State",
                            "Default/Preferences",
                            "Local State",
                        ):
                            s = os.path.join(src, rel)
                            d = os.path.join(dst, rel)
                            if os.path.isfile(s):
                                os.makedirs(os.path.dirname(d), exist_ok=True)
                                try:
                                    _shutil.copy2(s, d)
                                except Exception:
                                    pass
                        for rel in (
                            "Default/Local Storage",
                            "Default/Session Storage",
                            "Default/IndexedDB",
                        ):
                            s = os.path.join(src, rel)
                            d = os.path.join(dst, rel)
                            if os.path.isdir(s):
                                if os.path.exists(d):
                                    _shutil.rmtree(d, ignore_errors=True)
                                try:
                                    _shutil.copytree(s, d, ignore_dangling_symlinks=True)
                                except Exception:
                                    pass
                        _purge(dst)

                    if master:
                        _copy_sess(active, master)
                        print(f"💾 [登录态已保存] master ← {os.path.basename(active)}", flush=True)
                    if worker:
                        _copy_sess(active, worker)
                        print(f"💾 [登录态已保存] worker ← {os.path.basename(active)}", flush=True)
            except Exception as persist_ex:
                print(f"⚠️ [登录态回写失败] {persist_ex}", flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompts", required=True)
    parser.add_argument("--output_name", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--mode", default="video", choices=["video", "image", "avatar_scene", "text_video"],
                        help="video=逐分镜图生视频；image=Grok 文生图并从四张候选中优选，产出 scene_XX_selected.jpg；avatar_scene=主播实景多图口播视频（上传实景+主播三视图，从 _refs.json 读参考图）；text_video=纯文生视频（直接用提示词生成视频，不生图、不上传参考图）")
    args = parser.parse_args()

    if args.output_name:
        os.environ["GROK_OUTPUT_NAME"] = args.output_name

    success = asyncio.run(run_grok_automation(args.prompts, args.out, args.mode))
    raise SystemExit(0 if success else 1)
