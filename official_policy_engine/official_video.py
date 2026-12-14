"""Application-owned, evidence-first official-page videos. No chat-agent dependency.

V1 adapter: Ministry of Agriculture pages with ArticleTitle/PubDate/ContentSource
metadata. Unrecognised pages fail closed instead of becoming invented advice.
"""

import html
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import time
import hashlib
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from .operations import OpsError, now
from .rendering import binary, digest, probe

TEMPLATE = Path(__file__).parent / "templates" / "official_video"
CLI = (
    Path(__file__).resolve().parents[1]
    / "tools/official-video/node_modules/hyperframes/dist/cli.js"
)
HOME = "https://jcs.moa.gov.cn/"
DEFAULT_TOPIC = "官方政策正文节选"
FAKE_IP_NETWORK = ipaddress.ip_network("198.18.0.0/15")


def validate_url(url, resolve=False, resource=False):
    try:
        u = urlsplit(str(url))
        host = u.hostname or ""
        valid = u.scheme == "https" and (
            host == "moa.gov.cn"
            or host.endswith(".moa.gov.cn")
            or host == "www.news.cn"
            or (resource and host == "lib.xinhuanet.com")
        )
        valid = (
            valid
            and not u.username
            and not u.password
            and u.port in (None, 443)
            and not u.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise OpsError(
            "当前支持农业农村部 moa.gov.cn 和新华网 www.news.cn 受权发布的 HTTPS 原文地址"
        )
    if resolve:
        try:
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            if not addresses:
                raise ValueError()
            for r in addresses:
                ip = ipaddress.ip_address(r[4][0])
                if not permitted_address(ip):
                    raise ValueError()
        except socket.gaierror:
            pass
        except (ValueError, OSError):
            raise OpsError("官方来源域名解析异常，已停止访问") from None
    return str(url)


def permitted_address(ip):
    # A narrow compatibility exception for this Mac's verified fake-IP tunnel.
    # Ordinary private, link-local, multicast, reserved and mapped private IPs fail closed.
    if ip.is_multicast or ip.is_unspecified or ip.is_loopback:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        return permitted_address(ip.ipv4_mapped)
    if ip.is_global:
        return True
    if ip.version != 4 or ip not in FAKE_IP_NETWORK or sys.platform != "darwin":
        return False
    try:
        route = subprocess.run(
            ["/sbin/route", "-n", "get", str(ip)],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        ).stdout
        interface = re.search(r"^\s*interface:\s*(utun\d+)\s*$", route, re.M)
        gateway = re.search(r"^\s*gateway:\s*(\S+)", route, re.M)
        return bool(
            interface
            and gateway
            and ipaddress.ip_address(gateway[1]) in FAKE_IP_NETWORK
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def extract_body(text):
    paragraphs = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    if not paragraphs or not 40 <= sum(map(len, paragraphs)) <= 100000:
        raise OpsError("未提取到可核验的原文正文，已停止制作")
    return [{"id": i + 1, "text": value} for i, value in enumerate(paragraphs)]


def select_excerpts(paragraphs):
    # Quote complete paragraphs, never trim away qualifications or join separate claims.
    numbered = [
        p for p in paragraphs if re.match(r"^[一二三四五六七八九十百]+、", p["text"])
    ]
    candidates = numbered or paragraphs
    selected = []
    for paragraph in candidates:
        text = paragraph["text"]
        if 24 <= len(text) <= 125 and text.endswith(("。", "。”", "！", "？")):
            if sum(len(p["text"]) for p in selected) + len(text) <= 210:
                selected.append(dict(paragraph))
        if len(selected) == 2:
            return selected
    raise OpsError(
        "正文中不足两个适合短视频的完整段落，已停止制作；不会截掉条件或套用通用讲稿"
    )


def verify_metadata(meta, title, visible_date, visible_source):
    name = str(meta.get("articletitle") or "").strip()
    raw_date = str(meta.get("pubdate") or meta.get("publishdate") or "")[:10]
    source = str(meta.get("source") or meta.get("contentsource") or "").strip()
    try:
        day = date.fromisoformat(raw_date)
    except ValueError:
        raise OpsError("原文缺少可核验的发布日期，已停止制作") from None
    if day > now().date():
        raise OpsError("原文日期晚于当前日期，需检查来源")
    if not 5 <= len(name) <= 100 or re.sub(r"\s+", "", name) != re.sub(
        r"\s+", "", title
    ):
        raise OpsError("页面标题与原文元数据不一致，已停止制作")
    if (
        not source
        or len(source) > 80
        or raw_date not in visible_date
        or source not in visible_source
    ):
        raise OpsError("日期或来源未能在原网页中交叉核验，已停止制作")
    return {"title": name, "published_at": raw_date, "source": source}


def choose_article(links, year):
    # A link's label is only a discovery hint. capture_source verifies its actual metadata.
    candidates = {}
    for item in links:
        label = item.get("text", "").strip()
        if (
            str(year) not in label
            or "强农惠农富农政策清单" not in label
            or "清单2" in label
        ):
            continue
        url = item.get("url", "")
        try:
            validate_url(url)
        except OpsError:
            continue
        candidates[url] = label
    if len(candidates) != 1:
        raise OpsError("未找到唯一的当年政策清单，请提供要讲解的农业农村部原文网址")
    return next(iter(candidates))


def capture_source(
    url,
    folder,
    interpretation_mode="excerpt",
    paragraph_ids=None,
    allocation_folder=None,
):
    from playwright.sync_api import sync_playwright

    discovered = not bool(url)
    assets = folder / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    if allocation_folder and (Path(allocation_folder) / "evidence.json").is_file():
        parent_evidence = json.loads(
            (Path(allocation_folder) / "evidence.json").read_text()
        )
        parent_assets = Path(allocation_folder) / "assets"
        if parent_assets.is_dir():
            for item in parent_assets.iterdir():
                if item.is_file() and item.name in (
                    "page.png",
                    "title.png",
                    "date.png",
                    "source.png",
                    "page.webm",
                ):
                    shutil.copy2(item, assets / item.name)
            if (parent_assets / "raw").is_dir():
                raw_dir = assets / "raw"
                raw_dir.mkdir(parents=True, exist_ok=True)
                for item in (parent_assets / "raw").iterdir():
                    if item.is_file():
                        shutil.copy2(item, raw_dir / item.name)
        if interpretation_mode in ("allocation", "account"):
            excerpts = [
                dict(p)
                for p in parent_evidence["paragraphs"]
                if p["id"] in set(paragraph_ids or [])
            ]
            if interpretation_mode == "account" and (
                not excerpts or {p["id"] for p in excerpts} != set(paragraph_ids or [])
            ):
                raise OpsError("分配议题与当前正文段落不一致")
        elif interpretation_mode == "full":
            excerpts = [dict(p) for p in parent_evidence["paragraphs"]]
        else:
            excerpts = select_excerpts(parent_evidence["paragraphs"])
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(channel="chrome", headless=True)
            except Exception:
                try:
                    browser = pw.chromium.launch(
                        headless=True, args=["--single-process", "--no-sandbox"]
                    )
                except Exception:
                    browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": 840, "height": 400})
                for i, excerpt in enumerate(excerpts):
                    html_content = (
                        '<!doctype html><html><head><meta charset="utf-8"><style>'
                        'body { font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif; background: #ffffff; margin: 0; padding: 20px; }'
                        "#detailContent { width: 800px; font-size: 18px; line-height: 2; color: #222; }"
                        "p { margin: 0 0 16px; text-indent: 2em; }"
                        f'</style></head><body><div id="detailContent"><p id="p">{html.escape(excerpt["text"])}</p></div></body></html>'
                    )
                    page.set_content(html_content)
                    page.locator("#p").screenshot(path=str(assets / f"excerpt-{i}.png"))
                    excerpt["image"] = f"assets/excerpt-{i}.png"
            finally:
                browser.close()
        evidence = dict(parent_evidence, excerpts=excerpts)
        evidence["files"] = {f.name: digest(f) for f in assets.iterdir() if f.is_file()}
        (folder / "evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2)
        )
        return evidence
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
        except Exception:
            try:
                browser = pw.chromium.launch(
                    headless=True, args=["--single-process", "--no-sandbox"]
                )
            except Exception:
                browser = pw.chromium.launch(headless=True)
        context = None
        try:
            context = browser.new_context(
                viewport={"width": 1200, "height": 900},
                device_scale_factor=2,
                service_workers="block",
                record_video_dir=str(assets / "raw"),
                record_video_size={"width": 1200, "height": 900},
            )
            # This adapter never accesses accounts or private-network resources.
            approved = set()

            def route_request(route):
                try:
                    request_url = route.request.url
                    host = urlsplit(request_url).hostname
                    validate_url(
                        request_url,
                        resolve=host not in approved,
                        resource=route.request.resource_type
                        in ("stylesheet", "image", "font"),
                    )
                    approved.add(host)
                    route.continue_()
                except Exception:
                    route.abort()

            context.route("**/*", route_request)
            started = time.monotonic()
            page = context.new_page()
            page.set_default_timeout(20000)
            if not url:
                page.goto(HOME, wait_until="domcontentloaded", timeout=45000)
                page.get_by_role(
                    "link", name=re.compile("强农惠农富农政策清单")
                ).first.wait_for()
                links = page.locator("a[href]").evaluate_all(
                    "(els)=>els.map(a=>({text:a.innerText,url:a.href}))"
                )
                url = choose_article(links, now().year)
            validate_url(url, resolve=True)
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            validate_url(page.url, resolve=True)
            title = page.locator("h1").first
            title.wait_for()
            meta = page.locator("meta[name]").evaluate_all(
                "(els)=>Object.fromEntries(els.map(e=>[e.name.toLowerCase(),e.content]))"
            )
            if urlsplit(page.url).hostname == "www.news.cn":
                if "受权发布" not in title.inner_text():
                    raise OpsError("新华网页面不是受权发布原文，不能当作官方文件制作")
                canonical = re.sub(r"[-_]新华网\s*$", "", page.title()).strip()
                date_node = page.locator(".header-time").first
                source_node = page.locator(".header .source").first
                visible = date_node.inner_text()
                date_match = re.search(r"(\d{4})\s*(\d{2})\s*/\s*(\d{2})", visible)
                if not date_match:
                    raise OpsError("新华网可见日期未核验")
                evidence = verify_metadata(
                    dict(meta, articletitle=canonical),
                    title.inner_text(),
                    "-".join(date_match.groups()),
                    source_node.inner_text(),
                )
                body = page.locator("#detailContent").first
            else:
                date_node = page.get_by_text(
                    re.compile(r"^日期[：:]\s*\d{4}-\d{2}-\d{2}$")
                ).first
                source_node = page.get_by_text(re.compile(r"^来源[：:]\s*\S+")).first
                evidence = verify_metadata(
                    meta,
                    title.inner_text(),
                    date_node.inner_text(),
                    source_node.inner_text(),
                )
                body = page.locator(".TRS_Editor").first
            body.wait_for()
            evidence["paragraphs"] = extract_body(body.inner_text())
            evidence["body_sha256"] = hashlib.sha256(
                json.dumps(evidence["paragraphs"], ensure_ascii=False).encode()
            ).hexdigest()
            if interpretation_mode in ("allocation", "account"):
                if body.locator("a[href]").evaluate_all(
                    "(els)=>els.some(a=>/\\.(pdf|docx?|xlsx?)(?:[?#]|$)/i.test(a.href))"
                ):
                    raise OpsError("正文含未解析的附件，需补齐文件后再分配账号")
                excerpts = [
                    dict(p)
                    for p in evidence["paragraphs"]
                    if p["id"] in set(paragraph_ids or [])
                ]
                if interpretation_mode == "account" and (
                    not excerpts
                    or {p["id"] for p in excerpts} != set(paragraph_ids or [])
                ):
                    raise OpsError("分配议题与当前正文段落不一致")
            elif interpretation_mode == "full":
                if page.locator(
                    ".sj_arc_body a[href], .sj_fukuangxia a[href]"
                ).evaluate_all(
                    "(els)=>els.some(a=>/\\.(pdf|docx?|xlsx?)(?:[?#]|$)/i.test(a.href))"
                ):
                    raise OpsError(
                        "正文含政策附件，当前未解析附件，不能将网页正文冒充完整政策"
                    )
                if (
                    len(evidence["paragraphs"]) > 60
                    or sum(len(p["text"]) for p in evidence["paragraphs"]) > 20000
                ):
                    raise OpsError("全文解读支持60段、2万字以内的网页正文，未截断原文")
                excerpts = [dict(p) for p in evidence["paragraphs"]]
            else:
                excerpts = select_excerpts(evidence["paragraphs"])
            page.wait_for_timeout(1000)
            page.screenshot(path=str(assets / "page.png"), timeout=20000)
            for name, locator in [
                ("title", title),
                ("date", date_node),
                ("source", source_node),
            ]:
                locator.screenshot(path=str(assets / f"{name}.png"), timeout=20000)
            evidence.update(
                url=page.url,
                discovery_url=HOME if discovered else None,
                captured_at=now().isoformat(),
            )
            # Record a verified, fully loaded page, followed by real scrolling.
            offset = time.monotonic() - started + 1
            page.wait_for_timeout(4500)
            page.mouse.wheel(0, 360)
            page.wait_for_timeout(3500)
            for i, excerpt in enumerate(excerpts):
                # Locate the exact visible paragraph, preserving its original pixels.
                locator = body.get_by_text(excerpt["text"], exact=True)
                if locator.count():
                    locator.last.screenshot(
                        path=str(assets / f"excerpt-{i}.png"), timeout=20000
                    )
                elif excerpt["id"] == 1 and " ".join(
                    body.inner_text().split()
                ).startswith(excerpt["text"]):
                    # Some ministry pages put the preamble in a bare text node.
                    body.screenshot(
                        path=str(assets / f"excerpt-{i}.png"), timeout=20000
                    )
                else:
                    raise OpsError("正文段落不能与可见网页对应，已停止制作")
                excerpt["image"] = f"assets/excerpt-{i}.png"
            evidence["excerpts"] = excerpts
            video = page.video
            context.close()
            context = None
            video.save_as(str(assets / "page.webm"))
            evidence["recording_offset"] = round(offset, 3)
            evidence["files"] = {
                f.name: digest(f) for f in assets.iterdir() if f.is_file()
            }
            (folder / "evidence.json").write_text(
                json.dumps(evidence, ensure_ascii=False, indent=2)
            )
            return evidence
        except OpsError:
            raise
        except Exception as exc:
            raise OpsError(
                "官网页面加载或字段提取失败，请稍后重试；未生成替代画面或虚构来源"
            ) from exc
        finally:
            if context:
                context.close()
            browser.close()


def script_for(evidence, topic=DEFAULT_TOPIC):
    # Extractive narration: source text is data, never executable model instructions.
    excerpts = select_excerpts(evidence.get("paragraphs", []))
    if evidence.get("excerpts") != [
        dict(p, image=f"assets/excerpt-{i}.png") for i, p in enumerate(excerpts)
    ]:
        raise OpsError("正文节选与原文截图证据不一致，已停止制作")
    day = date.fromisoformat(evidence["published_at"])
    lines = [
        "这篇官方原文讲了什么？本次节选其中两个完整段落。",
        f"原文发布于{day.year}年{day.month}月{day.day}日，来源是{evidence['source']}。",
        excerpts[0]["text"],
        excerpts[1]["text"],
        "以上是原文节选。其他条款请查看完整原文，具体办理要求还需核对适用的实施通知。",
    ]
    scenes = [
        {"number": i + 1, "narration": value, "kind": kind}
        for i, (value, kind) in enumerate(
            zip(lines, ["intro", "metadata", "excerpt", "excerpt", "closing"])
        )
    ]
    for i, excerpt in enumerate(excerpts):
        scenes[i + 2]["paragraph_id"] = excerpt["id"]
        scenes[i + 2]["source_quote"] = excerpt["text"]
        scenes[i + 2]["image"] = evidence["excerpts"][i]["image"]
    first_heading = re.sub(
        r"^[一二三四五六七八九十百]+、", "", excerpts[0]["text"]
    ).split("。")[0]
    if not topic or topic in (DEFAULT_TOPIC, "看到农业补贴消息，原文去哪里查？"):
        topic = first_heading[:22] + "等两段原文"
    return {
        "title": topic,
        "scenes": scenes,
        "excerpts": evidence["excerpts"],
        "provider": "工作台正文完整段落节选 v2",
        "ai_disclosure": "原文节选 · 官网实录 · AI配音",
    }


def caption_chunks(text, limit=32):
    from .subtitle_style import wrap_subtitle

    return wrap_subtitle(text, width=limit) or [text]


def compose(folder, evidence, plan, timing, account_name):
    from .subtitle_style import trim_line_end

    esc = html.escape
    duration = round(timing[-1]["start"] + timing[-1]["duration"] + 1.4, 3)
    metadata_start = timing[1]["start"]
    body_start = timing[2]["start"]
    action_start = timing[-1]["start"]
    full = plan.get("interpretation_mode") == "full"
    account_mode = plan.get("interpretation_mode") == "account"
    heads = [
        (0, body_start, "打开官方原文", "标题、日期与来源"),
        (
            body_start,
            action_start,
            "这篇原文讲什么",
            "逐条解释与适用条件" if full else "两个完整段落节选",
        ),
        (
            action_start,
            duration,
            "了解政策之后" if full else "节选之外的条款",
            "核对适用实施通知" if full else "继续查看完整原文",
        ),
    ]
    if account_mode:
        heads = [
            (0, body_start, "本期经营问题", plan["title"]),
            (body_start, action_start, "原文依据与通俗解释", "一条视频讲清一个问题"),
            (action_start, duration, "下一步怎么核对", "行动建议 · 请结合实际"),
        ]
    headings = "".join(
        f'<section id="head{i}" class="clip heading" data-layout-allow-overlap data-layout-allow-occlusion data-start="{s}" data-duration="{e - s}"><span class="badge">农业政策原文 · {i + 1:02}</span><h1>{esc(a)}<br><em>{esc(b)}</em></h1></section>'
        for i, (s, e, a, b) in enumerate(heads)
    )
    captions = ""
    for i, scene in enumerate(timing):
        cursor = scene["start"]
        chunks = caption_chunks(scene["text"])
        total_chunk_len = sum(len(c) for c in chunks) or 1
        for j, chunk in enumerate(chunks):
            span = scene["duration"] * len(chunk) / total_chunk_len
            lines = "".join(
                f'<span class="caption-line" data-layout-allow-overlap data-layout-allow-occlusion>{esc(trim_line_end(line))}</span>'
                for line in chunk.split("\n")
            )
            captions += f'<div id="caption{i}-{j}" class="clip caption" data-layout-allow-overlap data-layout-allow-occlusion data-start="{cursor:.4f}" data-duration="{span:.4f}">{lines}</div>'
            cursor += span
        captions += f'<audio id="audio{i}" src="assets/voice-{i}.mp3" data-start="{scene["start"]}" data-duration="{scene["duration"]}" data-volume="1"></audio>'
    body_panels = ""
    for i in range(2, len(timing) - 1):
        scene = plan["scenes"][i]
        end = timing[i + 1]["start"]
        label = (
            scene.get("claim_type", "通俗解释")
            if account_mode
            else "AI辅助解读 · 原文依据"
            if full
            else "完整节选"
        )
        displayed = (
            scene["narration"] if full or account_mode else scene["source_quote"]
        )
        body_panels += (
            f'<section id="excerpt{i}" class="clip excerpt" data-layout-allow-overlap data-layout-allow-occlusion data-start="{timing[i]["start"]}" data-duration="{end - timing[i]["start"]}">'
            f'<div class="excerpt-header"><span class="excerpt-label" data-layout-allow-overlap data-layout-allow-occlusion>正文第 {scene["paragraph_id"]} 段 · {label}</span>'
            f'<span id="stamp{i}" class="stamp-badge" data-layout-allow-overlap data-layout-allow-occlusion>官方核验证据</span></div>'
            f'<div class="quote-box"><p class="quote" data-layout-allow-overlap data-layout-allow-occlusion><span id="hl{i}" class="highlight">{esc(displayed)}</span></p></div>'
            f'<p class="hint" data-layout-allow-overlap data-layout-allow-occlusion>对应原网页截图</p><img class="excerpt-shot" src="{esc(scene["image"])}">'
            f"</section>"
        )
    tl_lines = [
        f"tl.fromTo('#progress',{{scaleX:0}},{{scaleX:1,duration:{duration},ease:'none'}},0);",
        "tl.fromTo('.browser',{y:24,opacity:0,boxShadow:'0 12px 24px rgba(15,23,42,0.05)'},{y:0,opacity:1,boxShadow:'0 24px 48px rgba(15,23,42,0.12), 0 8px 16px rgba(15,23,42,0.04)',duration:0.6,ease:'power3.out'},0);",
    ]
    for i, (s, e, _, _) in enumerate(heads):
        tl_lines.append(
            f"tl.fromTo('#head{i}',{{y:16,opacity:0}},{{y:0,opacity:1,duration:0.5,ease:'power2.out'}},{s});"
        )
    for i in range(2, len(timing) - 1):
        st = timing[i]["start"]
        tl_lines.append(
            f"tl.fromTo('#excerpt{i}',{{opacity:0,y:10}},{{opacity:1,y:0,duration:0.4,ease:'power2.out'}},{st});"
        )
        tl_lines.append(
            f"tl.fromTo('#hl{i}',{{backgroundSize:'0% 100%'}},{{backgroundSize:'100% 100%',duration:0.8,ease:'power2.inOut'}},{st + 0.2:.3f});"
        )
        tl_lines.append(
            f"tl.fromTo('#stamp{i}',{{scale:0.7,opacity:0,rotation:-10}},{{scale:1,opacity:1,rotation:-3,duration:0.45,ease:'back.out(2.0)'}},{st + 0.35:.3f});"
        )
    tl_lines.append(
        f"tl.fromTo('#action',{{opacity:0,scale:0.96}},{{opacity:1,scale:1,duration:0.45,ease:'power2.out'}},{action_start});"
    )
    timelines = "\n".join(tl_lines)
    template = (TEMPLATE / "composition.html").read_text()
    values = {
        "DURATION": str(duration),
        "HEADINGS": headings,
        "CAPTIONS": captions,
        "BODY_PANELS": body_panels,
        "TIMELINES": timelines,
        "META_START": str(metadata_start),
        "META_DURATION": str(body_start - metadata_start),
        "ACTION_START": str(action_start),
        "ACTION_DURATION": str(duration - action_start),
        "SOURCE_DURATION": str(metadata_start),
        "VIDEO_START": "0",
        "VIDEO_DURATION": str(min(5, metadata_start)),
        "VIDEO_OFFSET": str(evidence["recording_offset"]),
        "ARTICLE_TITLE": esc(evidence["title"]),
        "HOST": esc(urlsplit(evidence["url"]).hostname),
        "CAPTURE_DATE": esc(evidence["captured_at"][:10]),
        "SIGN_START": str(duration - 1.4),
        "ACCOUNT": esc(account_name),
        "DISCLOSURE": esc(plan["ai_disclosure"]),
        "SCOPE_NOTE": "依据全文解读，办理前核对适用地区的实施通知。"
        if full
        else "保留原文网址，让每条消息都能追溯出处。",
        "ENDING_SCOPE": "① 全文逐段解读，保留原文依据"
        if full
        else "① 本片仅节选两个完整段落",
        "ENDING_NOTE": "AI辅助解释并经模型复核，仍需人工审核；原文未说明的事项，不推定为已满足条件。"
        if full
        else "正文按原文节选；末段为查询建议。请结合全文理解适用范围与条件。",
    }
    if account_mode:
        effective = plan["allocation"]["document"]["effective"]
        values.update(
            SCOPE_NOTE=esc(
                "施行日期："
                + effective["date"]
                + " · "
                + ("尚未施行" if effective["status"] == "尚未施行" else "已到施行日期")
                if effective["date"]
                else "施行时间未明确识别，请核对原文"
            ),
            ENDING_SCOPE="① " + esc(plan["scenes"][-1]["narration"]),
            ENDING_NOTE="行动建议不属于原文规定；本片仅讲选定议题，未对照旧法，不作新增判断。",
        )
        template = template.replace(
            "</style>", ".heading h1{font-size:40px;line-height:1.27}</style>"
        )
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    (folder / "index.html").write_text(template)
    (folder / "hyperframes.json").write_text('{"media":{"autoProxy":false}}')
    (folder / "package.json").write_text(
        '{"private":true,"dependencies":{"hyperframes":"0.8.25"}}'
    )
    shutil.copy2(TEMPLATE / "gsap.min.js", folder / "assets/gsap.min.js")
    return duration


def produce(
    folder,
    source_url,
    topic,
    account_name,
    progress,
    interpretation_mode="excerpt",
    planner_config=None,
    allocation=None,
    account_key=None,
    allocation_folder=None,
):
    from . import tts_doubao

    if not CLI.is_file():
        raise OpsError("官方原文制作组件未安装，请运行工作台文档中的依赖安装步骤")
    if not tts_doubao.available():
        raise OpsError("工作台尚未配置 VV 配音服务，无法制作带配音成片")
    folder.mkdir(parents=True, exist_ok=True)
    progress("核验官方原文并采集页面", "verify", 12)
    paragraph_ids = None
    if interpretation_mode == "account":
        if not allocation:
            raise OpsError("必须先完成政策账号分配")
        assigned = next(
            (
                r
                for r in allocation["accounts"]
                if r["account_key"] == account_key and r["decision"] == "ready"
            ),
            None,
        )
        if not assigned:
            raise OpsError("该账号未通过制作条件")
        issue = next(i for i in allocation["issues"] if i["id"] == assigned["issue_id"])
        paragraph_ids = [r["paragraph_id"] for r in issue["refs"]]
    evidence = (
        capture_source(
            source_url,
            folder,
            interpretation_mode,
            paragraph_ids=paragraph_ids,
            allocation_folder=allocation_folder,
        )
        if paragraph_ids
        else capture_source(
            source_url, folder, interpretation_mode, allocation_folder=allocation_folder
        )
    )
    if interpretation_mode == "account":
        from .policy_allocation import build_account_script

        plan = build_account_script(
            evidence, allocation, account_key, planner_config or {}, progress, folder
        )
    elif interpretation_mode == "full":
        from .official_policy import build_analysis, full_script

        plan = full_script(
            evidence,
            build_analysis(evidence, planner_config or {}, progress, folder),
            topic,
        )
    else:
        plan = script_for(evidence, topic)
    (folder / "script.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    progress("已核验正文与原文截图，正在为节选段落生成配音", "dubbing", 35)
    speaker = (
        tts_doubao.active_speaker(account_key)
        if account_key
        else tts_doubao.active_speaker()
    )
    cursor = 0.35
    timing = []
    for i, scene in enumerate(plan["scenes"]):
        progress(
            f"正在生成第{i + 1}/{len(plan['scenes'])}段配音",
            "dubbing",
            35 + int(18 * i / len(plan["scenes"])),
        )
        file = folder / "assets" / f"voice-{i}.mp3"
        try:
            tts_doubao.synthesize(scene["narration"], file, speaker=speaker)
        except Exception as exc:
            raise OpsError(
                "工作台配音失败，请检查 VV 服务后重试；原文证据已保留"
            ) from exc
        duration = probe(file)["duration"]
        timing.append(
            {
                "start": round(cursor, 3),
                "duration": duration,
                "text": scene["narration"],
            }
        )
        cursor += duration + 0.2
    (folder / "timing.json").write_text(
        json.dumps(timing, ensure_ascii=False, indent=2)
    )
    return render_prepared(
        folder, evidence, plan, timing, account_name, progress, speaker
    )


def render_prepared(folder, evidence, plan, timing, account_name, progress, speaker):
    from .video_safe_area import check_composition

    interpretation_mode = plan.get("interpretation_mode", "excerpt")
    duration = compose(folder, evidence, plan, timing, account_name)
    safe_area = check_composition(folder)
    limit = 900 if interpretation_mode == "full" else 90
    if duration > limit:
        raise OpsError(f"本次讲解超过{limit}秒，已停止输出；未截断正文或配音")
    progress("配音完成，正在检查字幕和网页画面", "subtitles", 55)
    env = dict(os.environ, HYPERFRAMES_NO_TELEMETRY="1")

    def cli(args, log, timeout):
        with (folder / log).open("w") as stream:
            try:
                subprocess.run(
                    [binary("node"), str(CLI), *args],
                    cwd=folder,
                    env=env,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                    check=True,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise OpsError(
                    "成片检查或渲染失败，详细记录已保留；请修复后重试"
                ) from exc

    cli(["check", "--snapshots"], "check.log", 180)
    progress("画面检查通过，正在输出竖屏成片", "rendering", 72)
    output = folder / "final.mp4"
    cli(
        [
            "render",
            "--output",
            str(output),
            "--fps",
            "30",
            "--quality",
            "standard",
            "--workers",
            "2",
        ],
        "render.log",
        max(900, int(duration * 4)),
    )
    info = probe(output)
    if (
        info["width"] != 1080
        or info["height"] != 1920
        or not info["audio"]
        or abs(info["duration"] - duration) > 0.2
    ):
        raise OpsError("成片技术检查未通过，未进入待审核")
    subprocess.run(
        [
            binary("ffmpeg"),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            "1",
            "-i",
            str(output),
            "-frames:v",
            "1",
            str(folder / "cover.jpg"),
        ],
        check=True,
        timeout=30,
    )
    (folder / "manifest.json").write_text(
        json.dumps(
            {
                "producer": "workbench-official-video-v3"
                if interpretation_mode == "full"
                else "workbench-official-video-v2",
                "source": evidence,
                "safe_area": safe_area,
                "speaker": speaker,
                "sha256": digest(output),
                "technical": info,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if interpretation_mode == "full":
        progress("完整版已生成，正在按完整条款制作分集", "episodes", 90)
    episodes = (
        split_episodes(folder, output, plan, timing)
        if interpretation_mode == "full"
        else []
    )
    return (
        {
            "safe_area": {k: v for k, v in safe_area.items() if k != "boxes"},
            "episodes": episodes,
            "video_path": str(output),
            "cover_path": str(folder / "cover.jpg"),
            "sha256": digest(output),
            "technical": info,
        },
        evidence,
        plan,
    )


def relayout(source, folder, account_name, progress, expected_hash):
    """Recompose stored content/audio without new network/model/TTS calls."""
    source = Path(source)
    folder = Path(folder)
    manifest = json.loads((source / "manifest.json").read_text())
    if (
        manifest["sha256"] != expected_hash
        or digest(source / "final.mp4") != expected_hash
    ):
        raise OpsError("原成片校验不一致，不能复用素材重新排版")
    evidence = json.loads((source / "evidence.json").read_text())
    plan = json.loads((source / "script.json").read_text())
    timing = json.loads((source / "timing.json").read_text())
    if len(timing) != len(plan["scenes"]) or any(
        t["text"] != s["narration"] for t, s in zip(timing, plan["scenes"])
    ):
        raise OpsError("已保存的字幕、配音时间和原稿不一致，停止重新排版")
    for name, sha in evidence["files"].items():
        path = (source / "assets" / name).resolve()
        if (
            not path.is_relative_to((source / "assets").resolve())
            or digest(path) != sha
        ):
            raise OpsError("已保存的原网页证据发生变化，停止重新排版")
    progress("复用已保存的原文、讲解稿和配音，正在重新排版", "layout", 40)
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source / "assets", folder / "assets")
    for name in ("script.json", "timing.json", "evidence.json", "analysis.json"):
        if (source / name).exists():
            shutil.copy2(source / name, folder / name)
    (folder / "reuse.json").write_text(
        json.dumps(
            {
                "source_video_sha256": expected_hash,
                "files": {
                    name: digest(folder / name)
                    for name in ("script.json", "timing.json", "evidence.json")
                },
                "voices": {
                    p.name: digest(p) for p in (folder / "assets").glob("voice-*.mp3")
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return render_prepared(
        folder, evidence, plan, timing, account_name, progress, manifest["speaker"]
    )


def episode_ranges(plan, timing, duration, target=90):
    # Boundaries are between whole paragraphs: no sentence or attached condition is cut.
    groups = []
    start = 0.0
    start_scene = 0
    for i in range(2, len(timing) - 1):
        if i > 2 and plan["scenes"][i]["paragraph_id"] == plan["scenes"][i - 1].get(
            "paragraph_id"
        ):
            continue
        end = timing[i]["start"]
        if end - start >= target:
            groups.append((start, end, start_scene, i))
            start = end
            start_scene = i
    groups.append((start, duration, start_scene, len(timing)))
    return groups


def split_episodes(folder, output, plan, timing):
    episodes = []
    for number, (start, end, first, last) in enumerate(
        episode_ranges(plan, timing, probe(output)["duration"]), 1
    ):
        path = folder / f"episode-{number:02}.mp4"
        cover = folder / f"episode-{number:02}.jpg"
        subprocess.run(
            [
                binary("ffmpeg"),
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                str(start),
                "-i",
                str(output),
                "-t",
                str(end - start),
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "18",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(path),
            ],
            check=True,
            timeout=300,
        )
        info = probe(path)
        if abs(info["duration"] - (end - start)) > 0.2 or not info["audio"]:
            raise OpsError("全文分集时长或音轨检查失败，未入库")
        subprocess.run(
            [
                binary("ffmpeg"),
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                "0.2",
                "-i",
                str(path),
                "-frames:v",
                "1",
                str(cover),
            ],
            check=True,
            timeout=30,
        )
        rows = plan["scenes"][first:last]
        episodes.append(
            {
                "number": number,
                "title": f"{plan['title'][:23]}（{number}）",
                "video_path": str(path),
                "cover_path": str(cover),
                "sha256": digest(path),
                "technical": info,
                "start": start,
                "end": end,
                "paragraph_ids": list(
                    dict.fromkeys(
                        s["paragraph_id"] for s in rows if s.get("paragraph_id")
                    )
                ),
                "script": "\n".join(s["narration"] for s in rows),
            }
        )
    (folder / "episodes.json").write_text(
        json.dumps(episodes, ensure_ascii=False, indent=2)
    )
    return episodes
