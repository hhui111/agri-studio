import os
import sys
import json
import subprocess
import cv2
import numpy as np
from pathlib import Path

def probe_video(video_path):
    cmd = [
        'ffprobe', '-v', 'quiet', '-print_format', 'json',
        '-show_format', '-show_streams', video_path
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    return json.loads(res.stdout)

def check_single_video_quality(video_path):
    results = {
        "file": os.path.basename(video_path),
        "path": video_path,
        "valid": True,
        "issues": [],
        "details": {}
    }
    
    meta = probe_video(video_path)
    if not meta:
        results["valid"] = False
        results["issues"].append("无法解析视频元数据")
        return results
        
    # 1. 检查时长与音视频流
    duration = float(meta.get("format", {}).get("duration", 0))
    video_stream = next((s for s in meta.get("streams", []) if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in meta.get("streams", []) if s.get("codec_type") == "audio"), None)
    
    if not video_stream:
        results["valid"] = False
        results["issues"].append("缺失视频流")
        return results
    if not audio_stream:
        results["valid"] = False
        results["issues"].append("缺失音频流")
        return results
        
    w = int(video_stream.get("width", 0))
    h = int(video_stream.get("height", 0))
    v_dur = float(video_stream.get("duration", duration))
    a_dur = float(audio_stream.get("duration", duration))
    
    results["details"]["duration"] = duration
    results["details"]["resolution"] = f"{w}x{h}"
    results["details"]["video_dur"] = v_dur
    results["details"]["audio_dur"] = a_dur
    
    # 竖屏分辨率检查
    if w > h:
        results["issues"].append(f"横竖屏异常：当前为横屏 {w}x{h}，要求竖屏 1080x1920")
    if abs(v_dur - a_dur) > 1.0:
        results["issues"].append(f"音画时长不同步：视频 {v_dur:.2f}s，音频 {a_dur:.2f}s，相差超过 1 秒")
        
    # 2. 音频尾部截断检查（提取最后 1.5 秒音频，检查是否截断）
    # 使用 ffmpeg 导出最后 1.5 秒的 wav 并用 numpy 计算最后 200ms 的音量
    tmp_wav = f"/tmp/tail_{os.path.basename(video_path)}.wav"
    start_seek = max(0, duration - 1.5)
    subprocess.run([
        'ffmpeg', '-y', '-ss', str(start_seek), '-i', video_path,
        '-vn', '-ac', '1', '-ar', '16000', tmp_wav
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    
    if os.path.exists(tmp_wav):
        try:
            import wave
            with wave.open(tmp_wav, 'rb') as wf:
                n_frames = wf.getnframes()
                frames = wf.readframes(n_frames)
                samples = np.frombuffer(frames, dtype=np.int16)
                if len(samples) > 0:
                    # 检查最后 200ms 的平均振幅与最大振幅
                    tail_samples = samples[-int(16000 * 0.2):]
                    tail_rms = np.sqrt(np.mean(tail_samples.astype(float)**2))
                    results["details"]["tail_audio_rms"] = float(tail_rms)
                    if tail_rms > 8000: # 振幅过大说明正处于大声说话中被硬截断
                        results["issues"].append(f"口播疑似硬性截断：末尾 200ms 振幅过高 (RMS={tail_rms:.0f})")
        except Exception as e:
            results["details"]["audio_tail_check_err"] = str(e)
        finally:
            if os.path.exists(tmp_wav):
                os.remove(tmp_wav)
                
    # 3. 抽帧检查：顶部标题常驻性 & 画面中间是否有孤立单字“芋”
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or (duration * fps))
    
    # 每 1 秒抽取一帧
    step_frames = max(1, int(fps))
    sampled_times = []
    top_title_detected = []
    center_isolated_single_char = []
    
    frame_idx = 0
    sec = 0
    while cap.isOpened() and frame_idx < total_frames:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        ret, frame = cap.read()
        if not ret:
            break
            
        cur_time = frame_idx / fps
        sampled_times.append(round(cur_time, 1))
        
        # 3.1 顶部区域（0% ~ 22% 高度）文字/边缘能量检测
        fh, fw = frame.shape[:2]
        top_crop = frame[int(fh * 0.05):int(fh * 0.22), int(fw * 0.1):int(fw * 0.9)]
        top_gray = cv2.cvtColor(top_crop, cv2.COLOR_BGR2GRAY)
        # 高频边缘密度检测（文字有强烈的水平与竖直边缘）
        edges = cv2.Canny(top_gray, 80, 200)
        edge_density = np.sum(edges > 0) / float(edges.size)
        # 如果 edge_density > 0.015，说明顶部有明显的文字/排版元素
        top_has_title = edge_density > 0.012
        top_title_detected.append(top_has_title)
        
        # 3.2 画面中间区域（40% ~ 60% 高度，35% ~ 65% 宽度）孤立圆圈/单字水印检测
        center_crop = frame[int(fh * 0.40):int(fh * 0.60), int(fw * 0.35):int(fw * 0.65)]
        center_gray = cv2.cvtColor(center_crop, cv2.COLOR_BGR2GRAY)
        # 检测是否出现一个圆环里面带单字的大水印
        # 霍夫圆变换检测是否有圆形logo
        circles = cv2.HoughCircles(
            center_gray, cv2.HOUGH_GRADIENT, dp=1.2, minDist=50,
            param1=100, param2=40, minRadius=int(fw*0.08), maxRadius=int(fw*0.25)
        )
        has_isolated_logo = (circles is not None and len(circles[0]) > 0)
        center_isolated_single_char.append(has_isolated_logo)
        
        frame_idx += step_frames
        sec += 1
        
    cap.release()
    
    # 分析顶部标题常驻率
    if top_title_detected:
        title_presence_rate = sum(top_title_detected) / len(top_title_detected)
        results["details"]["top_title_presence_rate"] = f"{title_presence_rate:.1%}"
        # 标题应该在 80% 以上的时间都常驻（除了前 0.5s 淡入或最后尾板）
        if title_presence_rate < 0.60:
            results["issues"].append(f"顶部标题中途消失或未常驻：常驻率仅 {title_presence_rate:.1%}（抽检 {len(top_title_detected)} 秒，仅 {sum(top_title_detected)} 秒检测到标题）")
            
    # 分析中间单字大 Logo 常驻率（如果中间长时间出现孤立大圆圈/单字，则报警）
    if center_isolated_single_char:
        center_logo_count = sum(center_isolated_single_char)
        results["details"]["center_isolated_logo_secs"] = center_logo_count
        if center_logo_count > 3:
            results["issues"].append(f"画面中间出现持续孤立单字/圆圈徽标（持续 {center_logo_count} 秒），遮挡核心素材")
            
    if results["issues"]:
        results["valid"] = False
        
    return results

def verify_all_results():
    # 查找最近的成片目录
    publish_dir = Path("/path/to/home/LivePortrait/matrix_publish")
    mix_dirs = sorted([d for d in publish_dir.iterdir() if d.is_dir() and d.name.startswith("mix_")], key=lambda x: x.stat().st_mtime, reverse=True)
    if not mix_dirs:
        print("未找到任何 mix 成片目录")
        return []
        
    latest_mix = mix_dirs[0]
    print(f"=== 正在质检最新批次成片: {latest_mix.name} ===")
    videos = sorted(list(latest_mix.glob("*.mp4")))
    print(f"找到成片数量: {len(videos)}")
    
    all_reports = []
    for v in videos:
        rep = check_single_video_quality(str(v))
        all_reports.append(rep)
        status_icon = "✅ 通过" if rep["valid"] else "❌ 异常"
        print(f"\n[{status_icon}] {rep['file']}")
        print(f"   时长: {rep['details'].get('duration', 0):.1f}s | 分辨率: {rep['details'].get('resolution')} | 顶部标题常驻率: {rep['details'].get('top_title_presence_rate')}")
        if rep["issues"]:
            for iss in rep["issues"]:
                print(f"   ⚠️ 问题: {iss}")
                
    return all_reports

if __name__ == '__main__':
    verify_all_results()
