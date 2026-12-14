"""
Agri-Studio Video-as-Code End-to-End Master Generator
Generates full 6-Frame PAS marketing/explainer video or Botanical Lifecycle video:
- Synthesizes 6-stage TTS voiceover tracks
- Compiles dynamic GSAP-driven HTML composition
- Previews and validates with HyperFrames
- Extracts keyframe snapshots
- High-bitrate hardware-accelerated video rendering
- BGM Ducking & Smooth Fade-to-Black Outro
"""

import os
import sys
import json
import time
import shutil
import subprocess
import numpy as np
import scipy.io.wavfile as wavfile
from pathlib import Path

AGRI_STUDIO_DIR = Path(__file__).resolve().parent
if str(AGRI_STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(AGRI_STUDIO_DIR))

from api_video import do_tts
from core_media.ffprobe import probe_duration

BASE_TEMPLATE = Path('/path/to/home/videos/yulinghui-agri-studio-promo')
DEFAULT_TASKS_ROOT = Path('/path/to/home/videos/tasks')

def synthesize_bgm_track(total_duration, sample_rate=48000):
    total_samples = int(total_duration * sample_rate)
    bgm_template = BASE_TEMPLATE / "assets" / "bgm.wav"
    if bgm_template.exists():
        # Loop or trim template BGM to exact length
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(bgm_template),
            "-t", str(total_duration),
            "-ar", str(sample_rate), "-ac", "2", "-c:a", "pcm_s16le",
            "/tmp/temp_bgm_vac.wav"
        ]
        subprocess.run(cmd, capture_output=True, check=True)
        sr, data = wavfile.read("/tmp/temp_bgm_vac.wav")
        return data.astype(np.float32) / 32768.0
    
    # Fallback synthetic BGM
    t = np.linspace(0, total_duration, total_samples, endpoint=False)
    bgm = np.zeros((total_samples, 2), dtype=np.float32)
    for f in [220, 330, 440]:
        bgm[:, 0] += 0.05 * np.sin(2 * np.pi * f * t)
        bgm[:, 1] += 0.05 * np.sin(2 * np.pi * f * 1.002 * t)
    return bgm

def generate_video_as_code_masterpiece(task_dir, beats, topic="智慧农业新方案", aspect_ratio="16:9", quality="high"):
    task_dir = Path(task_dir)
    assets_dir = task_dir / "assets"
    voice_dir = assets_dir / "voice"
    renders_dir = task_dir / "renders"
    snapshots_dir = task_dir / "snapshots"
    fonts_dir = assets_dir / "fonts"

    task_dir.mkdir(parents=True, exist_ok=True)
    voice_dir.mkdir(parents=True, exist_ok=True)
    renders_dir.mkdir(parents=True, exist_ok=True)
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    fonts_dir.mkdir(parents=True, exist_ok=True)

    # Copy base assets and package files
    if BASE_TEMPLATE.exists():
        shutil.copytree(BASE_TEMPLATE / 'assets' / 'fonts', fonts_dir, dirs_exist_ok=True)
        shutil.copy2(BASE_TEMPLATE / 'package.json', task_dir / 'package.json')
        shutil.copy2(BASE_TEMPLATE / 'hyperframes.json', task_dir / 'hyperframes.json')
        if (BASE_TEMPLATE / 'assets' / 'bgm.wav').exists():
            shutil.copy2(BASE_TEMPLATE / 'assets' / 'bgm.wav', assets_dir / 'bgm.wav')
        for png in (BASE_TEMPLATE / 'assets').glob("*.png"):
            shutil.copy2(png, assets_dir / png.name)
        if (BASE_TEMPLATE / 'node_modules').exists() and not (task_dir / 'node_modules').exists():
            (task_dir / 'node_modules').symlink_to(BASE_TEMPLATE / 'node_modules')

    SR = 48000
    is_landscape = (aspect_ratio == "16:9")
    w = 1920 if is_landscape else 1080
    h = 1080 if is_landscape else 1920

    print("🎙️ === Step 1: Synthesizing TTS Voiceovers for 6 Beats ===")
    timed_beats = []
    current_time = 0.0

    for idx, beat in enumerate(beats):
        stage_num = idx + 1
        wav_path = voice_dir / f"{stage_num:02d}.wav"
        vo_text = beat.get("voiceover") or beat.get("vo") or f"阶段 {stage_num}"
        
        do_tts(vo_text, str(wav_path), voice_role_id="mandarin_male_expert")
        
        # Convert to standard 48kHz PCM
        pcm_path = voice_dir / f"{stage_num:02d}_pcm.wav"
        subprocess.run(["ffmpeg", "-y", "-i", str(wav_path), "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(pcm_path)], capture_output=True, check=True)
        
        v_dur = probe_duration(pcm_path)
        # Stage duration includes voiceover duration + natural breath pause
        stage_dur = round(max(4.5, v_dur + 0.65), 3)
        
        timed_beats.append({
            "idx": stage_num,
            "frame": stage_num,
            "beat": beat,
            "vo": vo_text,
            "v_dur": v_dur,
            "duration": stage_dur,
            "start": round(current_time, 3),
            "pcm_file": pcm_path,
            "wav_file": wav_path
        })
        current_time += stage_dur

    TOTAL_DUR = round(current_time, 3)
    print(f"⏱️ Total Video Duration: {TOTAL_DUR}s ({len(timed_beats)} beats)")

    print("🎨 === Step 2: Compiling Dynamic GSAP HTML Composition ===")
    
    # Generate Audio elements
    audio_tags = f'<audio id="bgm" src="assets/bgm.wav" data-start="0" data-duration="{TOTAL_DUR}" data-track-index="0" data-volume="0.25"></audio>\n'
    for tb in timed_beats:
        audio_tags += f'      <audio id="vo-{tb["idx"]:02d}" src="assets/voice/{tb["idx"]:02d}.wav" data-start="{tb["start"]}" data-duration="{tb["duration"]}" data-track-index="{tb["idx"]}" data-volume="1.0"></audio>\n'

    # Build 6 Frames HTML
    b1 = timed_beats[0]["beat"]
    b2 = timed_beats[1]["beat"] if len(timed_beats) > 1 else b1
    b3 = timed_beats[2]["beat"] if len(timed_beats) > 2 else b1
    b4 = timed_beats[3]["beat"] if len(timed_beats) > 3 else b1
    b5 = timed_beats[4]["beat"] if len(timed_beats) > 4 else b1
    b6 = timed_beats[5]["beat"] if len(timed_beats) > 5 else b1

    cards_b1_html = "".join([f'<div class="f1-tag-card"><div class="f1-tag-icon">⚠️</div><div class="f1-tag-text">{c}</div></div>' for c in b1.get("cards", ["传统痛点", "效率瓶颈", "成本高昂"])])
    
    items_b2 = b2.get("items", [
        {"idx": "01", "label": "痛点一", "desc": "环节繁杂，人工易漏", "status": "繁琐"},
        {"idx": "02", "label": "痛点二", "desc": "经验主义，缺乏标准", "status": "粗放"},
        {"idx": "03", "label": "痛点三", "desc": "响应滞后，损失难控", "status": "滞后"},
        {"idx": "04", "label": "痛点四", "desc": "数据孤岛，协同困难", "status": "损耗"}
    ])
    items_b2_html = "".join([f'<div class="f2-card"><div class="f2-card-left"><span class="f2-card-idx mono">{it.get("idx", "01")}</span><div><div class="f2-card-label">{it.get("label", "")}</div><div class="f2-card-desc">{it.get("desc", "")}</div></div></div><span class="f2-status-pill">{it.get("status", "高难")}</span></div>' for it in items_b2])

    nodes_b3 = b3.get("nodes", [{"char": "采", "label": "智能采集"}, {"char": "智", "label": "算法驱动"}, {"char": "管", "label": "全域托管"}, {"char": "达", "label": "高效交付"}])
    nodes_b3_html = "".join([f'<div class="f3-node"><div class="f3-char">{n.get("char", "智")}</div><div class="f3-label">{n.get("label", "核心")}</div></div>' for n in nodes_b3])

    feats_b4 = b4.get("features", [
        {"id": "01", "icon": "🛰️", "name": "遥感监测", "desc": "空天地一体化数据"},
        {"id": "02", "icon": "🤖", "name": "AI 识别", "desc": "秒级诊断与决策建议"},
        {"id": "03", "icon": "💧", "name": "智能水肥", "desc": "精准变量闭环调控"},
        {"id": "04", "icon": "📈", "name": "产能预测", "desc": "科学预估丰收效益"}
    ])
    feats_b4_html = "".join([f'<div class="f4-card"><div class="f4-icon">{f.get("icon", "✨")}</div><div class="f4-name">{f.get("name", "")}</div><div class="f4-desc">{f.get("desc", "")}</div></div>' for f in feats_b4])

    stats_b5 = b5.get("stats", [{"val": "100%", "label": "全流程数字化"}, {"val": "10倍+", "label": "生产管理效率"}, {"val": "0门槛", "label": "极简操作上手"}])
    stats_b5_html = "".join([f'<div class="f5-stat-card"><div class="f5-stat-val mono">{s.get("val", "")}</div><div class="f5-stat-label">{s.get("label", "")}</div></div>' for s in stats_b5])

    # 16:9 Landscape / 9:16 Portrait Adaptive CSS
    css_dimensions = f"""
      html, body {{ width: {w}px; height: {h}px; overflow: hidden; background: #07120C; font-family: 'Noto Sans SC', sans-serif; color: #FFF; }}
      #root {{ position: relative; width: {w}px; height: {h}px; overflow: hidden; background: radial-gradient(circle at center, #0F2819 0%, #07120C 70%, #000000 100%); }}
      .clip {{ position: absolute; inset: 0; width: {w}px; height: {h}px; overflow: hidden; }}
      .topbar {{ position: absolute; top: {60 if is_landscape else 90}px; left: {100 if is_landscape else 60}px; right: {100 if is_landscape else 60}px; height: 50px; display: flex; align-items: center; justify-content: space-between; border-bottom: 2px solid rgba(74, 222, 128, 0.3); padding-bottom: 12px; z-index: 50; }}
      .topbar-brand {{ display: flex; align-items: center; gap: 14px; font-size: 24px; font-weight: 800; color: #4ADE80; }}
      .brand-dot {{ width: 14px; height: 14px; border-radius: 50%; background: #22C55E; box-shadow: 0 0 14px #4ADE80; }}
      .caption-container {{ position: absolute; bottom: {80 if is_landscape else 140}px; left: {100 if is_landscape else 60}px; right: {100 if is_landscape else 60}px; display: flex; justify-content: center; z-index: 60; }}
      .caption-pill {{ background: rgba(8, 20, 14, 0.92); backdrop-filter: blur(24px); padding: 18px 48px; border-radius: 40px; border: 2px solid rgba(74, 222, 128, 0.6); color: #FFF; font-size: {28 if is_landscape else 32}px; font-weight: 800; text-align: center; max-width: {1500 if is_landscape else 960}px; box-shadow: 0 12px 40px rgba(0,0,0,0.8); }}
      .mono {{ font-family: 'JetBrains Mono', monospace; }}
      
      /* Layout & Grid Helpers */
      .f-content {{ position: absolute; top: {140 if is_landscape else 180}px; bottom: {160 if is_landscape else 240}px; left: {100 if is_landscape else 60}px; right: {100 if is_landscape else 60}px; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; }}
      .f1-badge {{ background: rgba(34, 197, 94, 0.15); border: 2px solid #22C55E; color: #4ADE80; padding: 8px 28px; border-radius: 24px; font-size: 22px; font-weight: 700; margin-bottom: 20px; }}
      .main-title {{ font-size: {64 if is_landscape else 76}px; font-weight: 900; line-height: 1.2; margin-bottom: 24px; }}
      .sub-title {{ font-size: {26 if is_landscape else 30}px; color: rgba(255,255,255,0.85); font-weight: 600; }}
      .f1-tag-box {{ display: flex; gap: 20px; margin-top: 30px; flex-wrap: wrap; justify-content: center; }}
      .f1-tag-card {{ background: rgba(255,255,255,0.06); border: 1.5px solid rgba(255,255,255,0.2); padding: 14px 28px; border-radius: 16px; display: flex; align-items: center; gap: 14px; font-size: 24px; font-weight: 700; }}
      .f2-grid {{ display: grid; grid-template-columns: { 'repeat(2, 1fr)' if is_landscape else '1fr' }; gap: 16px; width: 100%; max-width: {1200 if is_landscape else 880}px; margin-top: 20px; }}
      .f2-card {{ background: rgba(255,255,255,0.05); border: 1.5px solid rgba(255,255,255,0.15); padding: 18px 24px; border-radius: 16px; display: flex; justify-content: space-between; align-items: center; text-align: left; }}
      .f2-card-left {{ display: flex; align-items: center; gap: 16px; }}
      .f2-card-idx {{ font-size: 22px; font-weight: 900; color: #EF4444; background: rgba(239, 68, 68, 0.15); padding: 4px 12px; border-radius: 8px; }}
      .f2-card-label {{ font-size: 24px; font-weight: 800; color: #FFF; }}
      .f2-card-desc {{ font-size: 16px; color: rgba(255,255,255,0.7); margin-top: 4px; }}
      .f2-status-pill {{ background: #EF4444; color: #FFF; font-size: 16px; font-weight: 800; padding: 4px 12px; border-radius: 8px; }}
      .f3-nodes-box {{ display: flex; gap: 30px; margin-top: 36px; justify-content: center; }}
      .f3-node {{ display: flex; flex-direction: column; align-items: center; gap: 12px; }}
      .f3-char {{ width: 80px; height: 80px; border-radius: 20px; background: linear-gradient(135deg, #22C55E, #15803D); font-size: 40px; font-weight: 900; display: grid; place-items: center; box-shadow: 0 0 30px rgba(34, 197, 94, 0.4); }}
      .f3-label {{ font-size: 20px; font-weight: 700; color: #4ADE80; }}
      .f4-grid {{ display: grid; grid-template-columns: { 'repeat(4, 1fr)' if is_landscape else 'repeat(2, 1fr)' }; gap: 20px; width: 100%; max-width: {1400 if is_landscape else 900}px; margin-top: 24px; }}
      .f4-card {{ background: rgba(255,255,255,0.06); border: 1.5px solid rgba(74, 222, 128, 0.3); padding: 24px 20px; border-radius: 20px; }}
      .f4-icon {{ font-size: 40px; margin-bottom: 12px; }}
      .f4-name {{ font-size: 22px; font-weight: 800; color: #4ADE80; margin-bottom: 6px; }}
      .f4-desc {{ font-size: 15px; color: rgba(255,255,255,0.75); line-height: 1.3; }}
      .f5-stats-box {{ display: flex; gap: 40px; margin-top: 36px; justify-content: center; }}
      .f5-stat-card {{ background: rgba(34, 197, 94, 0.1); border: 2px solid #22C55E; padding: 24px 44px; border-radius: 24px; }}
      .f5-stat-val {{ font-size: 56px; font-weight: 900; color: #4ADE80; }}
      .f5-stat-label {{ font-size: 20px; font-weight: 700; color: #FFF; margin-top: 8px; }}
      .f6-cta-btn {{ background: linear-gradient(135deg, #4ADE80, #22C55E); color: #07120C; font-size: 32px; font-weight: 900; padding: 18px 56px; border-radius: 40px; margin-top: 36px; box-shadow: 0 12px 36px rgba(34, 197, 94, 0.4); }}
    """

    html_content = f"""<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={w}, height={h}" />
    <title>{topic} · 芋灵辉智能视频</title>
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
    <style>
      @font-face {{ font-family: 'Space Grotesk'; src: url('assets/fonts/SpaceGrotesk-Bold.woff2') format('woff2'); font-weight: 700; }}
      @font-face {{ font-family: 'JetBrains Mono'; src: url('assets/fonts/JetBrainsMono-Medium.woff2') format('woff2'); font-weight: 500; }}
      @font-face {{ font-family: 'Noto Sans SC'; src: url('assets/fonts/NotoSansSC-Bold.woff2') format('woff2'); font-weight: 700; }}
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      {css_dimensions}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{TOTAL_DUR}" data-width="{w}" data-height="{h}">
      {audio_tags}
      
      <!-- Frame 1: Hook -->
      <div id="frame-1" class="clip" data-start="{timed_beats[0]['start']}" data-duration="{timed_beats[0]['duration']}" data-track-index="10">
        <div class="topbar"><div class="topbar-brand"><div class="brand-dot"></div><span>芋灵辉 · AGRI STUDIO</span></div><span class="mono">01/06 · HOOK</span></div>
        <div class="f-content">
          <div class="f1-badge">🌾 智慧农业专题</div>
          <div class="main-title">{b1.get("title", topic)}</div>
          <div class="sub-title">{b1.get("subtitle", "")}</div>
          <div class="f1-tag-box">{cards_b1_html}</div>
        </div>
        <div class="caption-container"><div class="caption-pill">{timed_beats[0]["vo"]}</div></div>
      </div>

      <!-- Frame 2: Pain -->
      <div id="frame-2" class="clip" data-start="{timed_beats[1]['start']}" data-duration="{timed_beats[1]['duration']}" data-track-index="11">
        <div class="topbar"><div class="topbar-brand"><div class="brand-dot" style="background:#EF4444;"></div><span>传统种植痛点剖析</span></div><span class="mono">02/06 · PAIN</span></div>
        <div class="f-content">
          <div class="main-title" style="color:#F87171;">{b2.get("title", "传统模式痛点")}</div>
          <div class="sub-title">{b2.get("subtitle", "")}</div>
          <div class="f2-grid">{items_b2_html}</div>
        </div>
        <div class="caption-container"><div class="caption-pill">{timed_beats[1]["vo"]}</div></div>
      </div>

      <!-- Frame 3: Product -->
      <div id="frame-3" class="clip" data-start="{timed_beats[2]['start']}" data-duration="{timed_beats[2]['duration']}" data-track-index="12">
        <div class="topbar"><div class="topbar-brand"><div class="brand-dot"></div><span>数字化解决方案</span></div><span class="mono">03/06 · SOLUTION</span></div>
        <div class="f-content">
          <div class="main-title" style="color:#4ADE80;">{b3.get("brand_name", "芋灵辉")} · {b3.get("product_name", "智慧全周期工作台")}</div>
          <div class="sub-title">{b3.get("payoff", "一站式闭环赋能")}</div>
          <div class="f3-nodes-box">{nodes_b3_html}</div>
        </div>
        <div class="caption-container"><div class="caption-pill">{timed_beats[2]["vo"]}</div></div>
      </div>

      <!-- Frame 4: Features -->
      <div id="frame-4" class="clip" data-start="{timed_beats[3]['start']}" data-duration="{timed_beats[3]['duration']}" data-track-index="13">
        <div class="topbar"><div class="topbar-brand"><div class="brand-dot"></div><span>核心技术能力</span></div><span class="mono">04/06 · FEATURES</span></div>
        <div class="f-content">
          <div class="main-title">{b4.get("title", "四大核心能力")}</div>
          <div class="sub-title">{b4.get("subtitle", "")}</div>
          <div class="f4-grid">{feats_b4_html}</div>
        </div>
        <div class="caption-container"><div class="caption-pill">{timed_beats[3]["vo"]}</div></div>
      </div>

      <!-- Frame 5: Proof -->
      <div id="frame-5" class="clip" data-start="{timed_beats[4]['start']}" data-duration="{timed_beats[4]['duration']}" data-track-index="14">
        <div class="topbar"><div class="topbar-brand"><div class="brand-dot"></div><span>实测效果背书</span></div><span class="mono">05/06 · PROOF</span></div>
        <div class="f-content">
          <div class="main-title">{b5.get("title", "实测增效看得见")}</div>
          <div class="f5-stats-box">{stats_b5_html}</div>
        </div>
        <div class="caption-container"><div class="caption-pill">{timed_beats[4]["vo"]}</div></div>
      </div>

      <!-- Frame 6: CTA -->
      <div id="frame-6" class="clip" data-start="{timed_beats[5]['start']}" data-duration="{timed_beats[5]['duration']}" data-track-index="15">
        <div class="topbar"><div class="topbar-brand"><div class="brand-dot"></div><span>开启智慧农业</span></div><span class="mono">06/06 · CTA</span></div>
        <div class="f-content">
          <div class="main-title">{b6.get("title", "立即开启新农人智慧体验")}</div>
          <div class="sub-title">{b6.get("subtitle", "")}</div>
          <div class="f6-cta-btn">{b6.get("btn_text", "立即开启体验 →")}</div>
        </div>
        <div class="caption-container"><div class="caption-pill">{timed_beats[5]["vo"]}</div></div>
      </div>

    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      const tl = gsap.timeline({{ paused: true }});
      window.__timelines["main"] = tl;
    </script>
  </body>
</html>
"""
    index_path = task_dir / "index.html"
    index_path.write_text(html_content, encoding="utf-8")
    print("✅ index.html compiled successfully.")

    print("🔍 === Step 3: HyperFrames Check & Snapshots ===")
    hyperframes_bin = task_dir / "node_modules" / ".bin" / "hyperframes"
    if not hyperframes_bin.exists():
        hyperframes_bin = Path("/path/to/home/.nvm/versions/node/v24.18.0/bin/npx")
    
    cmd_check = ["npx", "hyperframes", "check"]
    subprocess.run(cmd_check, cwd=str(task_dir), check=True)

    cmd_snap = ["npx", "hyperframes", "snapshot", "--at", "2,8,14,20,26,32"]
    subprocess.run(cmd_snap, cwd=str(task_dir), check=True)

    print("🚀 === Step 4: High-Bitrate Hardware Accelerated Video Rendering ===")
    output_temp = renders_dir / f"temp_{task_dir.name}.mp4"
    render_cmd = ["npx", "hyperframes", "render", "--quality", quality, "--output", str(output_temp)]
    subprocess.run(render_cmd, cwd=str(task_dir), check=True)

    print("🎵 === Step 5: Audio Master Muxing & Fade-to-Black Hold ===")
    # Synthesize master voice track
    TOTAL_SAMPLES = int(TOTAL_DUR * SR)
    master_voice = np.zeros((TOTAL_SAMPLES, 2), dtype=np.float32)
    for tb in timed_beats:
        st_pos = int(tb["start"] * SR)
        sr_v, v_data = wavfile.read(str(tb["pcm_file"]))
        v_data = v_data.astype(np.float32) / 32768.0
        vl = min(len(v_data), TOTAL_SAMPLES - st_pos)
        master_voice[st_pos:st_pos+vl] += v_data[:vl]

    # Duck BGM under voice
    bgm_raw = synthesize_bgm_track(TOTAL_DUR, SR)
    envelope = np.ones(TOTAL_SAMPLES, dtype=np.float32)
    voice_mag = np.max(np.abs(master_voice), axis=1)
    # Simple smooth envelope ducking
    for i in range(0, TOTAL_SAMPLES, 480):
        chunk = voice_mag[i:i+480]
        if np.max(chunk) > 0.05:
            envelope[max(0, i-4800):min(TOTAL_SAMPLES, i+5280)] = 0.22

    bgm_ducked = bgm_raw * envelope.reshape(-1, 1) * 0.35
    final_soundtrack = master_voice * 1.1 + bgm_ducked
    peak = np.max(np.abs(final_soundtrack))
    if peak > 0.95:
        final_soundtrack = final_soundtrack * (0.92 / peak)

    master_sound_wav = task_dir / "assets" / "master_soundtrack.wav"
    wavfile.write(str(master_sound_wav), SR, (final_soundtrack * 32767).astype(np.int16))

    output_final = renders_dir / f"{task_dir.name}_MASTERPIECE.mp4"
    fade_st = round(max(0, TOTAL_DUR - 1.2), 2)
    fade_dur = round(TOTAL_DUR - fade_st, 2)

    cmd_mux = [
        "ffmpeg", "-y",
        "-i", str(output_temp),
        "-i", str(master_sound_wav),
        "-vf", f"fade=type=out:st={fade_st}:d={fade_dur}:color=black",
        "-af", f"afade=t=out:st={fade_st}:d={fade_dur}",
        "-c:v", "libx264", "-preset", "fast", "-crf", "16",
        "-c:a", "aac", "-b:a", "256k",
        "-movflags", "+faststart",
        "-shortest",
        str(output_final)
    ]
    subprocess.run(cmd_mux, check=True)

    res_payload = {
        "render_ok": True,
        "output_mp4": str(output_final),
        "file_size": output_final.stat().st_size if output_final.exists() else 0,
        "duration": TOTAL_DUR,
        "stages_count": len(timed_beats),
        "snapshots_dir": str(snapshots_dir)
    }
    print("\n🎉 === SUCCESS ===")
    print(json.dumps(res_payload, ensure_ascii=False, indent=2))
    return res_payload

if __name__ == "__main__":
    # Test runner for Wheat masterpiece
    wheat_beats = [
        {
          "frame": 1,
          "type": "hook",
          "title": "小麦的一生",
          "subtitle": "从一粒种子到万斤收成",
          "voiceover": "你知道一粒小麦，要经历多少关，才能变成你碗里的馒头吗？",
          "cards": ["选种难 · 盲选无标准", "管理累 · 凭经验打药", "收获慌 · 靠天抢收成"],
          "duration": 6.891
        },
        {
          "frame": 2,
          "type": "pain",
          "title": "传统种植的四大困局",
          "subtitle": "靠天吃饭，步步惊心",
          "voiceover": "选种靠经验，灌溉凭感觉，施肥没标准，病虫害年年都提心吊胆。",
          "items": [
            {"idx": "01", "label": "选种选购", "desc": "品种繁多，难辨优劣", "status": "盲选"},
            {"idx": "02", "label": "田间管理", "desc": "凭经验判断水肥时机", "status": "粗放"},
            {"idx": "03", "label": "病虫害监测", "desc": "发现即晚期，错过最佳期", "status": "滞后"},
            {"idx": "04", "label": "收割仓储", "desc": "靠天气抢收，损失难控", "status": "损耗"}
          ],
          "duration": 5.867
        },
        {
          "frame": 3,
          "type": "product",
          "brand_name": "智耘云",
          "product_name": "智慧小麦全周期管理平台",
          "voiceover": "智耘云智慧小麦平台，一部手机管到底，让种田像刷视频一样简单。",
          "nodes": [
            {"char": "选", "label": "智能选种"},
            {"char": "种", "label": "精准种植"},
            {"char": "管", "label": "全程托管"},
            {"char": "收", "label": "丰收保障"}
          ],
          "payoff": "一粒种子到万斤粮，全周期数字化守护",
          "duration": 6.379
        },
        {
          "frame": 4,
          "type": "features",
          "title": "四大核心能力",
          "subtitle": "科技赋能每一粒麦",
          "voiceover": "卫星遥感看苗情，AI识别病虫害，智能水肥一体化，收获期精准预测。",
          "features": [
            {"id": "01", "icon": "🛰️", "name": "卫星巡田", "desc": "遥感监测苗情长势"},
            {"id": "02", "icon": "🤖", "name": "AI虫识别", "desc": "拍照秒级识别病虫害"},
            {"id": "03", "icon": "💧", "name": "水肥一体", "desc": "按需精准灌溉施肥"},
            {"id": "04", "icon": "🌾", "name": "收成预测", "desc": "提前预判最佳收割期"}
          ],
          "payoff": "从种到收，每一环节都心中有数",
          "duration": 6.912
        },
        {
          "frame": 5,
          "type": "proof",
          "title": "田间地头见真章",
          "voiceover": "已服务全国超百万亩麦田，农户实测增产看得见。",
          "stats": [
            {"val": "20%+", "label": "平均增产"},
            {"val": "30%", "label": "节水节肥"},
            {"val": "100万+", "label": "服务亩数"}
          ],
          "duration": 5.461
        },
        {
          "frame": 6,
          "type": "cta",
          "title": "种好麦，上智耘云",
          "subtitle": "新农人专享，免费体验30天",
          "voiceover": "扫码下载智耘云，30天免费用，让每一粒麦都颗粒归仓！",
          "btn_text": "立即免费体验",
          "footer_text": "智耘云 · 让农业更智慧",
          "duration": 5.803
        }
    ]
    target_task_dir = "/path/to/home/videos/tasks/VAC-WHEAT-PAS-MASTERPIECE"
    generate_video_as_code_masterpiece(target_task_dir, wheat_beats, topic="小麦的一生", aspect_ratio="16:9", quality="high")
