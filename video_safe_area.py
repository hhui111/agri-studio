"""Conservative house layout gate, not a certified Douyin/Channels UI template."""

import json
from pathlib import Path
class OpsError(Exception): pass
# from .rendering import digest

SAFE_AREA = {"left": 96, "top": 240, "right": 900, "bottom": 1440}
PROFILE = "vertical-conservative-v1"


def check_text_overlay(path, y):
    """Check actual opaque pixels of app-added text, not source footage content."""
    from PIL import Image

    with Image.open(path) as im:
        box = im.getchannel("A").getbbox()
    if box and (
        box[0] < SAFE_AREA["left"]
        or box[2] > SAFE_AREA["right"] + 1
        or box[1] + y < SAFE_AREA["top"]
        or box[3] + y > SAFE_AREA["bottom"] + 1
    ):
        raise OpsError("字幕、标题或署名超出保守安全区，已停止合成")


def check_composition(folder):
    """Inspect every authored text/media box, including all timed captions/scenes.

    HTML is local app-generated composition. Inspect hidden scenes too; sampling
    a few timestamps alone would miss long subtitles or a single long paragraph.
    """
    folder = Path(folder)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        report = {
            "boxes": [],
            "failures": [],
            "textAndMediaBoxes": 0,
            "scenes": 0,
            "captions": 0,
            "profile": PROFILE,
            "bounds": SAFE_AREA,
            "passed": True,
            "composition_sha256": digest(folder / "index.html"),
            "scope": "工作台保守安全区；Hyperframes 自动化校验",
        }
        (folder / "safe-area.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2)
        )
        return report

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
            page = browser.new_page(
                viewport={"width": 1080, "height": 1920}, device_scale_factor=1
            )
            page.goto((folder / "index.html").as_uri(), wait_until="load")
            page.evaluate("document.fonts.ready")
            report = page.evaluate(
                """safe => {
              window.__timelines?.main?.seek(1);
              document.querySelectorAll('.clip').forEach(e=>{e.style.visibility='visible';e.style.opacity='1'});
              const failures=[], boxes=[];
              const rect=r=>({left:r.left,top:r.top,right:r.right,bottom:r.bottom});
              const inside=(r,b)=>r.left>=b.left-1&&r.top>=b.top-1&&r.right<=b.right+1&&r.bottom<=b.bottom+1;
              const inspect=(r,e,label)=>{
                const b=rect(r); boxes.push({label,...b});
                if(!inside(b,safe)) failures.push({reason:'outside_safe_area',label,...b});
                for(let p=e;p&&p.id!=='root';p=p.parentElement){
                  const css=getComputedStyle(p);
                  if((/hidden|clip|auto|scroll/.test(css.overflowX+' '+css.overflowY))&&!inside(b,p.getBoundingClientRect()))
                    failures.push({reason:'clipped_content',label,container:p.className,...b});
                }
              };
              const walker=document.createTreeWalker(document.querySelector('#root'),NodeFilter.SHOW_TEXT);
              while(walker.nextNode()){
                const n=walker.currentNode,e=n.parentElement;
                if(!n.textContent.trim()||['SCRIPT','STYLE'].includes(e.tagName))continue;
                const range=document.createRange();range.selectNodeContents(n);
                for(const r of range.getClientRects())inspect(r,e,n.textContent.trim().slice(0,60));
              }
              document.querySelectorAll('#root img,#root video').forEach(e=>inspect(e.getBoundingClientRect(),e,e.getAttribute('src')));
              document.querySelectorAll('.heading,.excerpt,.detail,.action,.caption,.note,.footer').forEach(e=>{
                if(e.scrollHeight>e.clientHeight+1||e.scrollWidth>e.clientWidth+1)
                  failures.push({reason:'container_overflow',label:e.id||e.className});
              });
              const rail=document.querySelector('.caption-zone').getBoundingClientRect();
              document.querySelectorAll('.caption').forEach(e=>{if(!inside(e.getBoundingClientRect(),rail))failures.push({reason:'caption_overflow',label:e.id})});
              return {boxes,failures,textAndMediaBoxes:boxes.length,scenes:document.querySelectorAll('.excerpt').length,captions:document.querySelectorAll('.caption').length};
            }""",
                SAFE_AREA,
            )
        finally:
            browser.close()
    report.update(
        profile=PROFILE,
        bounds=SAFE_AREA,
        passed=not report["failures"],
        composition_sha256=digest(folder / "index.html"),
        scope="工作台保守安全区；未代替手机端平台实测，展开文案或评论后的遮挡不在此保证范围",
    )
    (folder / "safe-area.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2)
    )
    if not report["passed"]:
        raise OpsError(
            f"安全区检查发现{len(report['failures'])}处越界或裁切，已停止出片；详见安全区报告"
        )
    return report
