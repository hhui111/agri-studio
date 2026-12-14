// 👴 老照片工坊前端交互逻辑
let currentUploadedBase64 = null;
let currentRestoredPath = null;

function initOldPhotoTab() {
    console.log("Old Photo Studio initialized");
}

function handlePhotoSelect(event) {
    const file = event.target.files[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = function(e) {
        currentUploadedBase64 = e.target.result;
        const origImg = document.getElementById('previewOriginalImg');
        if (origImg) origImg.src = currentUploadedBase64;
    };
    reader.readAsDataURL(file);
}

function payloadEngineIsAi() {
    return (document.getElementById('restoreEngine')?.value || 'ai') === 'ai';
}

async function triggerRestorePhoto() {
    const btn = document.getElementById('btnRestorePhoto');
    const level = document.getElementById('enhancementLevel')?.value || 'balanced';
    const tip = document.getElementById('restoreStatusTip');

    if (btn) {
        btn.disabled = true;
        btn.innerText = payloadEngineIsAi() ? "⏳ AI 修复中，约 30 秒..." : "⏳ 正在修复中...";
    }
    if (tip) tip.style.display = 'none';

    try {
        const payload = {
            action: 'old_photo_restore',
            enhancement_level: level,
            engine: document.getElementById('restoreEngine')?.value || 'ai',
            colorize: document.getElementById('restoreColorize')?.value || 'auto',
            quality: document.getElementById('restoreQuality')?.value || 'hd'
        };
        if (currentUploadedBase64) {
            payload.image_data = currentUploadedBase64;
        }

        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json();

        if (data.success && data.data) {
            currentRestoredPath = data.data.restored_path;
            const restoredImg = document.getElementById('previewRestoredImg');
            if (restoredImg) {
                restoredImg.src = data.data.restored_url + '?t=' + Date.now();
            }
            if (tip) {
                const d = data.data;
                const parts = [`✅ 修复完成：${d.width}×${d.height}`];
                if (d.engine === 'ai') {
                    parts.push(d.colorized ? '已上色' : '未上色');
                    if (d.scratch_pixels) parts.push('已补划痕');
                    if (d.seconds) parts.push(`用时 ${d.seconds} 秒`);
                } else {
                    parts.push('基础调色');
                }
                tip.innerText = parts.join(' · ');
                tip.style.display = 'block';
            }
            const row = document.getElementById('restoreDownloadRow');
            const pv = document.getElementById('btnDownloadPreview');
            const hd = document.getElementById('btnDownloadRestored');
            if (row && pv && hd) {
                if (data.data.preview_url) {
                    pv.href = data.data.preview_url;
                    pv.style.display = '';
                } else {
                    pv.style.display = 'none';
                }
                hd.href = data.data.restored_url;
                row.style.display = 'flex';
            }
        } else {
            alert("修复失败: " + (data.error || "未知异常"));
        }
    } catch (err) {
        console.error("Restore error:", err);
        alert("请求异常: " + err.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerText = "✨ 开始修复";
        }
    }
}

async function triggerMakeVideo() {
    const btn = document.getElementById('btnMakeVideo');
    const text = document.getElementById('videoNarrationText')?.value || '';
    const voice = document.getElementById('videoVoiceSelect')?.value || 'zh-CN-XiaoxiaoNeural';
    const statusTip = document.getElementById('videoStatusTip');

    if (btn) {
        btn.disabled = true;
        btn.innerText = "⏳ 渲染合成中...";
    }
    if (statusTip) statusTip.innerText = "状态：Edge-TTS配音 + FFmpeg镜头渲染中...";

    try {
        const payload = {
            action: 'old_photo_make_video',
            text: text,
            voice: voice,
            restored_path: currentRestoredPath
        };

        const res = await fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json();

        if (data.success && data.data) {
            const player = document.getElementById('previewVideoPlayer');
            const dlBtn = document.getElementById('btnDownloadVideo');
            if (player) {
                player.src = data.data.video_url + '?t=' + Date.now();
                player.load();
            }
            if (dlBtn) {
                dlBtn.href = data.data.video_url;
            }
            if (statusTip) {
                statusTip.innerText = "状态：✅ 视频渲染成功！可直接下载交付客户。";
                statusTip.style.color = "#10b981";
            }
        } else {
            alert("视频合成失败: " + (data.error || "未知异常"));
            if (statusTip) statusTip.innerText = "状态：渲染出错";
        }
    } catch (err) {
        console.error("Make video error:", err);
        alert("请求异常: " + err.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerText = "🎞️ 渲染电影级纪念视频";
        }
    }
}

function loadOldPhotoSamples() {
    const origImg = document.getElementById('previewOriginalImg');
    const restoredImg = document.getElementById('previewRestoredImg');
    const player = document.getElementById('previewVideoPlayer');

    if (origImg) origImg.src = "/static/old_photo/samples/vintage_sample_1.jpg?v=" + Date.now();
    if (restoredImg) restoredImg.src = "/static/old_photo/samples/vintage_sample_restored.jpg?v=" + Date.now();
    if (player) {
        player.src = "/static/old_photo/samples/test_video.mp4";
        player.load();
    }
    const tip = document.getElementById('restoreStatusTip');
    if (tip) tip.style.display = 'none';
}

function copyAutoReplyText() {
    const text = "您好！请直接把老照片平铺在光线充足的地方，手机垂直拍照发我，或者发扫描件原图（尽量发‘原图’保证清晰度）。我会先为您免费出局部高清对比效果，满意后再确认交付，请放心把珍贵记忆交给我！";
    navigator.clipboard.writeText(text).then(() => {
        alert("已复制闲鱼拍下即发话术！");
    }).catch(err => {
        console.error("复制失败:", err);
    });
}

window.initOldPhotoTab = initOldPhotoTab;
window.handlePhotoSelect = handlePhotoSelect;
window.triggerRestorePhoto = triggerRestorePhoto;
window.triggerMakeVideo = triggerMakeVideo;
window.loadOldPhotoSamples = loadOldPhotoSamples;
window.copyAutoReplyText = copyAutoReplyText;
