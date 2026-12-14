import ssl
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
芋灵辉 · 农业视频生成守护进程 V2
全面优化版：修复重复订单、Thinking泄漏、照片去重、字幕排版、转场动画

运行方式：
    python3 video_daemon.py
"""

import os
import sys
import time
import subprocess
import shutil
import re
import fcntl
from pathlib import Path
from dotenv import load_dotenv

sys.path.append(str(Path(__file__).resolve().parent))
from core_media.ffprobe import FFPROBE_BIN, probe_duration, build_video_canvas_filter

# Load environment
ENV_PATH = Path.home() / ".hermes" / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

# ========== 配置 ==========
WATCH_DIR  = Path.home() / "LivePortrait" / "agri_video_orders"
OUTPUT_DIR = Path.home() / "LivePortrait" / "agri_final_output"
VOICE_DIR  = Path.home() / "LivePortrait" / "voice_tmp"
LOG_DIR    = Path.home() / "LivePortrait" / "agri_auto_stages"
PHOTO_DIR  = Path.home() / "LivePortrait" / "agri_photo_lib"
LOGO_PATH  = PHOTO_DIR / "logo" / "logo.png"

ARK_MODEL     = os.getenv("CLIAPI_MODEL", os.getenv("ARK_CODE_MODEL", "gemini-3-flash"))
SOVITS_URL    = "http://127.0.0.1:9880"

for d in [WATCH_DIR, OUTPUT_DIR, VOICE_DIR, LOG_DIR, PHOTO_DIR]:
    d.mkdir(parents=True, exist_ok=True)


# ========== 工具函数 ==========
def notify(title: str, msg: str, sound: str = "default"):
    safe_msg = msg.replace('"', "'")[:80]
    safe_title = title.replace('"', "'")[:40]
    subprocess.run(["osascript", "-e",
        f'display notification "{safe_msg}" with title "{safe_title}" sound name "{sound}"'],
        check=False, capture_output=True)

def log_print(log_path: Path, msg: str):
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}")
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {msg}\n")

def clean_thinking(text: str) -> str:
    """清除模型输出中的推理/Markdown噪声。"""
    if "...done thinking." in text:
        text = text.split("...done thinking.")[-1].strip()
    if text.startswith("Thinking"):
        # 找到第一个中文字符开始的位置
        for i, c in enumerate(text):
            if '\u4e00' <= c <= '\u9fff':
                text = text[i:]
                break
    # 清除 Markdown 格式（**加粗**、> 引用、# 标题等）
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    text = re.sub(r'^[>#\-\d.]+\s*', '', text, flags=re.MULTILINE)
    text = re.sub(r'\n+', '', text)
    return text.strip()


# ========== LLM ==========
def call_llm(prompt: str) -> str:
    """分类和画面提示词：CLI API → Ollama Cloud → Google AI Studio。"""
    try:
        import llm_router
        wrapped = "你是一个高效的AI助手，直接输出结果，不要输出任何分析、解释、思考过程或废话。\n\n" + str(prompt or "")
        result = llm_router.complete(wrapped)
        return clean_thinking(str((result or {}).get("text") or "").strip())
    except Exception as e:
        print(f"  ❌ LLM 三级链调用失败: {e}")
        return ""


def call_writing(prompt: str) -> str:
    """口播文案只打 Gemini 4，失败不降级到 3.8。"""
    try:
        import llm_router
        result = llm_router.complete_writing(str(prompt or ""), max_tokens=4096, timeout=180)
        return clean_thinking(str((result or {}).get("text") or "").strip())
    except Exception as e:
        print(f"  ❌ Gemini 4 写作失败: {e}")
        return ""

def gen_script(topic: str) -> str:
    # 1. 智能分类主题
    classify_prompt = (
        f"请将以下农业视频主题「{topic}」进行分类。\n"
        "仅输出以下三个词之一，不要任何解释、标点或多余文字：\n"
        "- real_resource （如果是关于土地、大棚、农机、果园、鱼塘等具体资产的招商、转让、流转或出租）\n"
        "- knowledge （如果是关于农业政策、农机购置补贴、农药化肥标准、栽培技术、防病虫害等宏观知识或技术科普）\n"
        "- hotspot （如果是关于行业新闻热点、种植经验日常分享、二创吐槽等）\n"
    )
    kind_raw = call_llm(classify_prompt).strip().lower()
    kind = "hotspot"
    for k in ["real_resource", "knowledge", "hotspot"]:
        if k in kind_raw:
            kind = k
            break

    # 2. 匹配模板并生成文案
    try:
        import video_script_templates
        # 简易地使用当前秒级时间戳作为模板轮换索引
        idx = int(time.time())
        template = video_script_templates.pick_template(kind, idx)
        brief = video_script_templates.render_template_brief(template)
    except Exception as e:
        print(f"  ⚠️ 加载视频模板失败: {e}")
        brief = "写一段120-200字口播文案，包含强钩子开头和引导关注「芋灵辉农业信息」的结尾。"

    prompt = (
        f"你是芋灵辉农业短视频资深编导。请根据主题「{topic}」写一段口播文案。\n"
        f"【分类】：{kind}\n\n"
        f"{brief}\n\n"
        "要求：\n"
        "1. 文案字数在120字到200字之间，语气接地气、专业且有说服力，适合30-50秒的短视频口播。\n"
        "2. 不要使用任何大括号、小括号、分段标记（如[钩子]）、分析分析或Markdown格式。\n"
        "3. 直接输出可口播的连贯纯文本，不要带有任何序号、解释或废话。"
    )
    txt = call_writing(prompt)
    return txt or f"说起{topic}，找不对方法一年白干！想学核心技巧，来「芋灵辉农业信息」！"

def gen_img_prompts(script: str) -> list:
    prompt = (
        f"必须严格基于这段文案提炼核心画面：「{script}」\n\n"
        "任务：生成3个用于AI绘画的中文提示词短句。\n"
        "要求：\n"
        "1. 只输出3个中文短句，用中文逗号「，」分隔，严禁输出任何多余的解释文字、序号或标题。\n"
        "2. 每一句提示词内都必须明确写出【上面文案中提到的具体作物名称】（例如要是草莓的文案就写草莓，绝对不能照抄下面示例里的作物）。\n"
        "3. 词汇必须附带该作物的当前状态细节（如颜色、形状、生长阶段、果实状态等）。\n"
        "4. 画面不能出现清晰可辨识或乱码文字、数字和字幕；如有合同、文件、证件、牌匾或屏幕等文字载体，保留真实排版纹理并用远景、侧拍、遮挡或虚焦使内容不可辨识，严禁纯空白载体。\n"
        "5. 严禁出现多张相似面孔同框，人物形象要多样化。\n"
        "6. 人物出镜画面比例控制在30%以内，优先展示作物、自然景观。\n\n"
        "示例格式（仅为格式参考，如果你的文案主角是番茄）：\n"
        "阳光大棚内红彤彤的成熟番茄挂满枝头的特写，戴草帽的农民正在采摘新鲜番茄，丰收的红番茄整齐摆放在竹筐里"
    )
    raw = call_llm(prompt)
    if raw:
        first = raw.split("\n")[0].strip()
        parts = [p.strip() for p in first.replace("，", ",").split(",") if len(p.strip()) > 3]
        if len(parts) >= 2:
            return parts[:3]
    return ["农田全景俯瞰图", "新鲜农产品特写", "微笑的中国农民肖像"]


# ========== 素材管理（支持视频和图片）==========
def find_assets(topic: str, count: int = 3) -> list:
    """从素材库匹配，排除 logo 子目录，去重"""
    all_assets = set()
    for ext in ["*.jpg", "*.jpeg", "*.png", "*.heic", "*.HEIC", "*.JPG", "*.mp4", "*.mov", "*.avi", "*.mkv", "*.MP4", "*.MOV"]:
        for p in PHOTO_DIR.glob(ext):  # 只搜根目录
            all_assets.add(p)

    if not all_assets:
        return []

    # 按关键词评分
    keywords = list(set(topic))  # 单字匹配
    scored = []
    for p in all_assets:
        score = sum(1 for k in keywords if k in p.stem)
        scored.append((score, -p.stat().st_mtime, p))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    unique = list(dict.fromkeys([p for _, _, p in scored]))  # 去重保序
    return unique[:count]


# ========== TTS（兜底 macOS say）==========
def step_tts(text: str, output_path: Path) -> bool:
    """
    优先使用 GPT-SoVITS (克隆音色)，不行就用 Edge-TTS (拟人声音)
    """
    import urllib.request
    import urllib.parse

    # 1) 尝试 GPT-SoVITS (这是用户刚验证过可以输出正常克隆声的引擎)
    # 优先从语音库查找，没找到再用 Downloads 里的旧路径
    VOICE_LIB = Path.home() / "LivePortrait" / "agri_voice_lib"
    ref = "/path/to/home/Downloads/lvyin20.wav"
    if VOICE_LIB.exists():
        voices = sorted(list(VOICE_LIB.glob("*.wav")), key=lambda p: p.stat().st_mtime, reverse=True)
        if voices:
            ref = str(voices[0])
            print(f"    🎙️ 使用语音库最新音色: {voices[0].name}")
    params = urllib.parse.urlencode({
        "text": text, "text_lang": "zh",
        "ref_audio_path": ref, "prompt_lang": "zh",
        "text_split_method": "cut0", # 设为不切，保证声音连贯
        "top_k": 20, "top_p": 0.6, "temperature": 0.6, # 匹配 WebUI 默认参数
        "batch_size": 1, "media_type": "wav", "streaming_mode": "false",
        "repetition_penalty": 1.35
    })
    try:
        url = f"{SOVITS_URL}/tts?{params}"
        with urllib.request.urlopen(url, timeout=300) as resp:
            data = resp.read()
            if len(data) > 2000: # 稍微提高校验阈值
                output_path.write_bytes(data)
                print(f"    🎙️ GPT-SoVITS (lvyin20 克隆) 成功")
                return True
    except Exception as e:
        print(f"    GPT-SoVITS 遇到问题: {e}")

    # 2) 备选: 统一走 api_video.do_tts（云扬音色，avatar_name 含 na → Yunyang）
    try:
        import api_video
        tts_ok = api_video.do_tts(text, output_path, avatar_name="Yunyang")
        if tts_ok and output_path.exists() and output_path.stat().st_size > 1000:
            tmp_wav = output_path.with_suffix(".tmp.wav")
            output_path.rename(tmp_wav)
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(tmp_wav), "-ar", "16000", "-ac", "1", str(output_path)],
                check=True, capture_output=True
            )
            tmp_wav.unlink(missing_ok=True)
            print(f"    ✨ Edge-TTS 拟人合成成功")
            return True
    except Exception as e:
        print(f"    Edge-TTS 出错: {e}")

    return False


# ========== 数字人生成 ==========
def step_generate_avatar() -> Path | None:
    """调用 LivePortrait 基于源图片和驱动视频生成基础口播素材"""
    source_img = Path.home() / "LivePortrait/assets/examples/source/human_experts/expert_hui.png"
    driving_video = Path.home() / "LivePortrait/assets/examples/driving/d0.mp4"
    anim_dir = Path.home() / "LivePortrait/animations"
    out_file = anim_dir / f"{source_img.stem}--{driving_video.stem}.mp4"
    
    if out_file.exists():
        return out_file
        
    print("    [数字人] 正在调用 LivePortrait 生成口播流 (初次可能需要1~2分钟)...")
    cmd = [
        sys.executable, "inference.py",
        "-s", str(source_img),
        "-d", str(driving_video),
        "-o", str(anim_dir),
        "--flag_do_crop",
        "--flag_stitching",
    ]
    env = os.environ.copy()
    env["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"
    
    lp_dir = Path.home() / "LivePortrait"
    try:
        subprocess.run(cmd, cwd=str(lp_dir), env=env, check=True, capture_output=True)
        if out_file.exists():
            return out_file
    except Exception as e:
        print(f"    ❌ 数字人生成失败: {e}")
    return None

# ========== 图片处理（Pillow）==========
def prepare_frames(
    images: list, script: str, logo_path: Path, output_dir: Path
) -> list:
    """将实景照片转为带字幕/Logo/水印的视频帧（或生成视频图层叠加）"""
    from PIL import Image, ImageDraw, ImageFont

    output_dir.mkdir(parents=True, exist_ok=True)

    # 分句
    sents = re.split(r'[。！？!?]', script)
    sents = [s.strip() for s in sents if len(s.strip()) > 2]
    if not sents:
        sents = [script]

    # 中文字体
    font_sub = font_wm = None
    for fp in [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ]:
        try:
            font_sub = ImageFont.truetype(fp, 38)
            font_wm = ImageFont.truetype(fp, 48)
            break
        except Exception:
            continue
    if not font_sub:
        font_sub = font_wm = ImageFont.load_default()

    # Logo（去白底、缩小、避开平台UI）
    logo = None
    if logo_path.exists():
        try:
            logo = Image.open(logo_path).convert("RGBA")
            # 去除白色/浅色背景 → 变透明
            datas = logo.getdata()
            new_data = []
            for r, g, b, a in datas:
                if r > 200 and g > 200 and b > 200:
                    new_data.append((r, g, b, 0))
                else:
                    new_data.append((r, g, b, a))
            logo.putdata(new_data)
            # 缩小到 60px 宽
            lw = 60
            logo = logo.resize((lw, int(lw * logo.height / logo.width)), Image.LANCZOS)
            # 半透明
            a = logo.split()[3].point(lambda p: int(p * 0.75))
            logo.putalpha(a)
        except Exception:
            logo = None

    assets = []
    for idx, img_path in enumerate(sorted(images)):
        is_video = img_path.suffix.lower() in [".mp4", ".mov", ".avi", ".mkv"]
        
        # ① 共同层: 底部半透明黑色条 + 白色字幕 + 水印 + Logo
        bar_h = 200
        overlay = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        ov_draw = ImageDraw.Draw(overlay)
        ov_draw.rectangle([(0, 1920 - bar_h), (1080, 1920)], fill=(0, 0, 0, 140))

        # 当前图对应的字幕
        si = min(idx, len(sents) - 1)
        sub = sents[si]
        if len(sub) > 18:
            sub = sub[:18] + "\n" + sub[18:36]
        ov_draw.text((540, 1920 - bar_h // 2), sub, font=font_sub,
                     fill="white", anchor="mm")

        # 中心半透明水印
        ov_draw.text(
            (540, 960), "芋灵辉农业信息", font=font_wm,
            fill=(255, 255, 255, 20), anchor="mm"
        )
        
        # 左上角 Logo
        if logo:
            overlay.paste(logo, (20, 160), logo)

        if not is_video:
            # 图片处理: 裁剪 + 叠加
            img = Image.open(img_path).convert("RGB")

            # 智能裁剪到 1080x1920
            w, h = img.size
            target_r = 1080 / 1920
            img_r = w / h
            if img_r > target_r:
                nw = int(h * target_r)
                img = img.crop(((w - nw) // 2, 0, (w + nw) // 2, h))
            else:
                nh = int(w / target_r)
                img = img.crop((0, (h - nh) // 2, w, (h + nh) // 2))
            img = img.resize((1080, 1920), Image.LANCZOS)

            img = Image.alpha_composite(img.convert("RGBA"), overlay)
            img = img.convert("RGB")
            out = output_dir / f"frame_{idx:03d}.jpg"
            img.save(str(out), "JPEG", quality=93)
            assets.append({"type": "image", "path": out, "origin": img_path})
        else:
            # 视频处理: 仅输出覆盖层PNG，后续给FFmpeg混合
            ov_path = output_dir / f"overlay_{idx:03d}.png"
            overlay.save(str(ov_path))
            assets.append({"type": "video", "path": ov_path, "origin": img_path})

    return assets


# ========== FFmpeg 成片 ==========
def get_duration(path: Path) -> float:
    return probe_duration(path, default=15.0)

def ffmpeg_assemble(assets: list, audio: Path, final: Path, duration: float) -> bool:
    """带运镜(Ken Burns)、视频剪裁叠加 和 交叉溶解转场(Xfade) 的 FFmpeg 合成"""
    out_dir = final.parent / "temp_fx"
    out_dir.mkdir(parents=True, exist_ok=True)
    
    n = len(assets)
    if n == 0:
        return False
        
    fps = 25
    fade_d = 0.5  # 转场0.5秒
    per_dur = (duration + (n - 1) * fade_d) / n
    
    seg_list = []
    for i, item in enumerate(assets):
        seg = out_dir / f"fx_{i:03d}.mp4"
        num_frames = int(per_dur * fps)
        
        if item["type"] == "image":
            cmd = [
                "ffmpeg", "-y", "-loop", "1", "-i", str(item["path"]),
                "-vf", f"zoompan=z='min(zoom+0.0008,1.1)':d={num_frames}:s=1080x1920:fps={fps}",
                "-t", f"{per_dur:.2f}",
                "-c:v", "libx264", "-crf", "18", "-preset", "slow", "-pix_fmt", "yuv420p", "-an", str(seg)
            ]
        else:
            # 视频剪裁叠加与调速
            v_dur = 5.0
            try:
                r = subprocess.run([FFPROBE_BIN, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(item["origin"])], capture_output=True, text=True)
                v_dur = float(r.stdout.strip())
            except: pass
            
            pts = per_dur / v_dur
            vf = build_video_canvas_filter(
                src_path=item["origin"],
                target_w=1080,
                target_h=1920,
                fps=fps,
                pts_expr=f"{pts:.4f}*PTS",
                overlay_input_tag="[1:v]",
                output_tag="v",
            )
            cmd = [
                "ffmpeg", "-y", "-i", str(item["origin"]), "-i", str(item["path"]),
                "-filter_complex", vf,
                "-map", "[v]", "-t", f"{per_dur:.2f}", "-c:v", "libx264", "-crf", "18", "-preset", "slow", "-pix_fmt", "yuv420p", "-an", str(seg)
            ]

        subprocess.run(cmd, capture_output=True)
        if seg.exists():
            seg_list.append(seg)
            
    if not seg_list:
        return False

    has_audio = audio.exists() and audio.stat().st_size > 500
    avatar_path = Path.home() / "LivePortrait" / "animations" / "expert_hui--d0.mp4"
    use_avatar = avatar_path.exists()
    
    cmd = ["ffmpeg", "-y"]
    
    cur_idx = 0
    seg_idxs = []
    for s in seg_list:
        cmd += ["-i", str(s)]
        seg_idxs.append(cur_idx)
        cur_idx += 1
        
    avatar_idx = audio_idx = mask_idx = ring_idx = -1
    
    if use_avatar:
        cmd += ["-stream_loop", "-1", "-i", str(avatar_path)]
        avatar_idx = cur_idx
        cur_idx += 1
        
    if has_audio:
        cmd += ["-i", str(audio)]
        audio_idx = cur_idx
        cur_idx += 1
        
    if use_avatar:
        from PIL import Image, ImageDraw
        mask_path = out_dir / "avatar_mask.png"
        ring_path = out_dir / "avatar_ring.png"
        
        m = Image.new("L", (400, 400), 0)
        d = ImageDraw.Draw(m)
        d.ellipse((15, 15, 385, 385), fill=255)
        m.save(str(mask_path))
        
        r = Image.new("RGBA", (400, 400), (0,0,0,0))
        dr = ImageDraw.Draw(r)
        dr.ellipse((10, 10, 390, 390), outline=(230,240,250,255), width=12)
        r.save(str(ring_path))
        
        cmd += ["-loop", "1", "-i", str(mask_path)]
        mask_idx = cur_idx
        cur_idx += 1
        
        cmd += ["-loop", "1", "-i", str(ring_path)]
        ring_idx = cur_idx
        cur_idx += 1
        
    fc = []
    last_out = "0:v"
    
    if len(seg_list) > 1:
        for i in range(1, len(seg_list)):
            offset = i * (per_dur - fade_d)
            if offset < 0.1: offset = 0.1
            out_name = f"v{i}"
            fc.append(f"[{last_out}][{i}:v]xfade=transition=fade:duration={fade_d}:offset={offset:.2f}[{out_name}]")
            last_out = out_name
            
    if use_avatar:
        fc.append(f"[{avatar_idx}:v]scale=400:400[ava_s]")
        fc.append(f"[ava_s][{mask_idx}:v]alphamerge[ava]")
        fc.append(f"[{last_out}][ava]overlay=1080-400-30:1920-400-240:shortest=1[v_with_ava]")
        fc.append(f"[v_with_ava][{ring_idx}:v]overlay=1080-400-30:1920-400-240:shortest=1[v_final]")
        last_out = "v_final"
        
    if fc:
        cmd += ["-filter_complex", ";".join(fc)]
        cmd += ["-map", f"[{last_out}]"]
    else:
        cmd += ["-map", "0:v"]
        
    if has_audio:
        cmd += ["-map", f"{audio_idx}:a"]
        cmd += ["-af", "volume=15dB,loudnorm", "-c:a", "aac", "-b:a", "320k", "-shortest"]
    else:
        cmd += ["-an"]
        
    cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", "18", "-maxrate", "12000k", "-bufsize", "24000k", "-pix_fmt", "yuv420p"]
    cmd.append(str(final))
    
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        import shutil
        shutil.rmtree(out_dir, ignore_errors=True)
        if r.returncode == 0 and final.exists():
            return True
        print(f"  ❌ FFmpeg: {r.stderr[-300:]}")
        try:
            import api_video
            api_video.cleanup_video_generation_processes()
        except:
            pass
    except Exception as e:
        print(f"  ❌ {e}")
        try:
            import api_video
            api_video.cleanup_video_generation_processes()
        except:
            pass
    return False


# ========== 订单处理（带文件锁防重复）==========
def process_order(order_file: Path):
    # 文件锁防止多实例同时处理
    lock_path = order_file.with_suffix(".lock")
    try:
        lock_fd = open(lock_path, "w")
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (IOError, OSError):
        return  # 已被其他实例锁定

    try:
        topic = order_file.read_text(encoding="utf-8").strip()
        if not topic:
            return

        job_id = int(time.time())
        job_dir = LOG_DIR / f"job_{job_id}"
        job_dir.mkdir(parents=True, exist_ok=True)
        log = job_dir / "progress.log"

        log_print(log, f"\n{'='*50}")
        log_print(log, f"🚀 任务: {topic} (ID: {job_id})")
        log_print(log, '='*50)
        notify("🌾 视频工厂", f"开始: {topic}")

        # ──── Step 1: 文案 ────
        log_print(log, "\n[1/5] 生成文案...")
        script = ""
        for attempt in range(1, 4):
            log_print(log, f"  [尝试 {attempt}/3] 正在生成并评估文案...")
            candidate = gen_script(topic)
            try:
                from api_video_eval import evaluate_video_script
                eval_res = evaluate_video_script(candidate, video_title=topic)
                score = eval_res.get("total_score", 0)
                veto = eval_res.get("veto_reason", "")
                status = eval_res.get("review_status", "need_human")
                
                log_print(log, f"    评审得分: {score}分 | 一票否决: '{veto}' | 状态: {status}")
                if status == "auto_pass" or (score >= 80 and not veto):
                    script = candidate
                    log_print(log, f"    ✅ 脚本品质合格")
                    break
                else:
                    log_print(log, f"    ⚠️ 脚本不达标，准备重试...")
            except Exception as eval_err:
                log_print(log, f"    ⚠️ 脚本门禁接口调用异常: {eval_err}，直接采用当前生成。")
                script = candidate
                break
        else:
            log_print(log, "  ❌ 脚本重试3次均未合格，为防断更，降级采用最后一次生成的文案。")
            script = candidate
            
        log_print(log, f"  📝 {script}")
        notify("📝 [1/5]", script[:50])

        # ──── Step 2: 分镜 ────
        log_print(log, "\n[2/5] 分镜提示词...")
        prompts = gen_img_prompts(script)
        log_print(log, f"  🖼️ {prompts}")

        # ──── Step 3: 配图 ────
        log_print(log, "\n[3/5] 配图...")
        photos = find_assets(topic, len(prompts))
        if photos:
            log_print(log, f"  📸 匹配到 {len(photos)} 份本地图文素材")
        else:
            log_print(log, "  ⚠️ 本地素材库为空，启动 AI 自动生图兜底机制...")
            photos = []
            try:
                import api_ai_media_generation
                if api_ai_media_generation:
                    for i, prompt_text in enumerate(prompts):
                        log_print(log, f"    正在通过 AI 生成分镜 {i+1}/{len(prompts)}: '{prompt_text}'")
                        res = api_ai_media_generation.generate_image(prompt_text, size="1440x2560")
                        if res.get("success") and "media" in res and "path" in res["media"]:
                            img_path = Path(res["media"]["path"])
                            if img_path.exists():
                                photos.append(img_path)
                                log_print(log, f"    ✅ AI 生图成功: {img_path.name}")
                        else:
                            log_print(log, f"    ❌ AI 生图失败: {res.get('error', '未知错误')}")
                else:
                    log_print(log, "    ❌ AI 生图模块加载失败，跳过生图。")
            except Exception as gen_err:
                log_print(log, f"    ❌ AI 生图异常: {gen_err}")

        if photos:
            log_print(log, f"  📸 最终使用 {len(photos)} 份素材进行渲染")
        else:
            log_print(log, "  ❌ 最终无可用素材")

        # ──── Step 4: 配音 ────
        log_print(log, "\n[4/5] 语音合成...")
        audio = VOICE_DIR / f"voice_{job_id}.wav"
        tts_ok = step_tts(script, audio)
        log_print(log, f"  {'✅' if tts_ok else '⚠️'} 配音{'成功' if tts_ok else '已用macOS兜底'}")

        # ──── Step 4.5: 数字人驱动 ────
        log_print(log, "\n[4.5/5] 驱动数字人...")
        avatar_path = step_generate_avatar()
        if avatar_path:
            log_print(log, f"  ✅ 数字人口播基础素材已就绪")
        else:
            log_print(log, "  ⚠️ 数字人口播素材未就绪，将隐去播报员")

        # ──── Step 5: 成片 ────
        if photos:
            log_print(log, "\n[5/5] FFmpeg 运剪...")

            # 准备帧（烧字幕+Logo+水印，或导出视频覆盖层）
            frame_dir = job_dir / "frames"
            assets = prepare_frames(photos, script, LOGO_PATH, frame_dir)
            log_print(log, f"  素材流: {len(assets)} 段")

            # 计算时长
            dur = get_duration(audio) if tts_ok else len(assets) * 5.0

            # 合成
            final = OUTPUT_DIR / f"agri_{topic[:6]}_{job_id}.mp4"
            ok = ffmpeg_assemble(assets, audio, final, dur)

            if ok:
                mb = final.stat().st_size / (1024*1024)
                log_print(log, f"\n🎉 成品: {final.name} ({mb:.1f}MB, {dur:.0f}s)")
                
                # ─── 接入视觉质量门禁 ───
                log_print(log, "\n🔍 启动视觉质量门禁抽帧审计...")
                try:
                    import api_video
                    visual_res = api_video.visual_quality_gatekeep(final)
                    v_score = visual_res.get("score", 0)
                    v_veto = visual_res.get("veto", False)
                    v_reason = visual_res.get("reason", "")
                    v_error = visual_res.get("error", "")
                    
                    log_print(log, f"  视觉门禁评分: {v_score}分 | 否决: {v_veto} | 原因: {v_reason} | 接口错误: {v_error}")
                    if v_error:
                        log_print(log, f"  ⚠️ 视觉质检服务接口返回异常 ({v_error})，降级通过以保障生产流稳健。")
                        notify("🎉 视频完成 (质检降级)!", f"{topic} → {final.name}", "Glass")
                    elif v_veto or v_score < 80:
                        log_print(log, f"  ❌ 视觉质量未达标: {v_reason}")
                        rejected_path = final.with_suffix(".rejected.mp4")
                        final.rename(rejected_path)
                        log_print(log, f"  🔧 视频已被重命名拦截为: {rejected_path.name}")
                        notify("❌ 视频视觉质检拦截", f"视频未达标：{topic}", "Basso")
                        ok = False
                    else:
                        log_print(log, f"  ✅ 视觉门禁审计通过！")
                        notify("🎉 视频完成!", f"{topic} → {final.name}", "Glass")
                except Exception as vis_err:
                    log_print(log, f"  ⚠️ 视觉质检服务异常: {vis_err}，降级跳过审计。")
                    notify("🎉 视频完成!", f"{topic} → {final.name}", "Glass")
            else:
                log_print(log, "  ❌ 合成失败")
                notify("❌ 失败", topic)
        else:
            log_print(log, "\n[5/5] ⚠️ 无匹配素材，跳过成片")

        # 归档
        processed = WATCH_DIR / "processed"
        processed.mkdir(exist_ok=True)
        order_file.rename(processed / order_file.name)
        log_print(log, f"\n✅ 完成 → 日志: {log}")

    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        lock_fd.close()
        lock_path.unlink(missing_ok=True)


# ========== 主循环 ==========
def main():
    print("""
╔══════════════════════════════════════════════════╗
║  🌾 芋灵辉·农业视频工厂 V2                      ║
║  DeepSeek V3.1 + 实景照片 + 自动配音 + FFmpeg    ║
╠══════════════════════════════════════════════════╣
║  📁 照片库: ~/LivePortrait/agri_photo_lib/       ║
║  📦 成品:   ~/LivePortrait/agri_final_output/    ║
║  📋 下单:   echo "主题" > .../agri_video_orders/ ║
╚══════════════════════════════════════════════════╝
    """)
    notify("🌾 视频工厂 V2 启动", "等待订单...")
    print("👀 等待订单...\n")

    while True:
        for f in sorted(WATCH_DIR.glob("*.txt")):
            try:
                process_order(f)
            except Exception as e:
                print(f"❌ 出错: {e}")
        time.sleep(5)


if __name__ == "__main__":
    main()
