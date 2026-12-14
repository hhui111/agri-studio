/**
 * 批量去水印页签 - 使用 core.js 中的 api() 函数
 */
async function initWatermarkTab() {
    console.log("✨ 批量去水印页签初始化...");
    refreshWMStatus();
    
    // 启动 5 秒自动轮询
    if (window._wmPoll) clearInterval(window._wmPoll);
    window._wmPoll = setInterval(refreshWMStatus, 5000);
}

function startBatchWM() {
  const ratio = document.querySelector('input[name="wm-ratio"]:checked')?.value || '16:9';
  api('start_batch_wm', {ratio: ratio}).then(res => {
    if (res.success) {
      showToast(res.message || '🚀 批量去水印任务已启动');
      refreshWMStatus();
    } else {
      showToast('❌ 启动失败: ' + (res.error || '未知错误'), 'error');
    }
  }).catch(e => console.error('startBatchWM error:', e));
}

function stopBatchWM() {
  // 移除确认对话框，直接停止
  const stopBtn = document.getElementById('btn-stop-wm');
  if (stopBtn) {
    stopBtn.disabled = true;
    stopBtn.innerText = '🛑 正在停止...';
  }
  
  api('stop_batch_wm', {}).then(res => {
    if (res.success) {
      showToast(res.message || '🛑 任务已成功停止');
      refreshWMStatus();
    } else {
      showToast('❌ 停止失败: ' + (res.error || '未知错误'), 'error');
    }
  }).catch(e => {
    console.error('stopBatchWM error:', e);
  }).finally(() => {
    if (stopBtn) {
      stopBtn.disabled = false;
      stopBtn.innerText = '🛑 停止处理';
    }
  });
}

function openWMFolder(type) {
  api('open_wm_folder', {type: type}).catch(e => console.error('openWMFolder error:', e));
}

function refreshWMStatus() {
  api('get_wm_status', {}).then(res => {
    if (!res || !res.success) return;

    // 更新数量
    const inEl = document.getElementById('wm-input-count');
    const outEl = document.getElementById('wm-output-count');
    if (inEl) inEl.innerText = `${res.input_count} 个视频待处理`;
    if (outEl) outEl.innerText = `${res.output_count} 个视频已完成`;

    // 更新已完成列表
    const list = document.getElementById('wm-finished-list');
    if (list) {
        if (res.finished_videos && res.finished_videos.length > 0) {
          safeSetHTML(list, res.finished_videos.map(v => `
            <div class="wm-video-item">
              <div class="wm-video-name" title="${escapeHtml(v.name)}">${escapeHtml(v.name)}</div>
              <div style="font-size:11px; color:#666">${escapeHtml(v.time)} | ${escapeHtml(v.size)}</div>
              <div class="wm-video-actions" style="margin-top:auto">
                <button class="btn btn-secondary" style="padding:6px 12px; font-size:12px; flex:1" onclick="viewWMVideo('${v.path}')">👁️ 查看</button>
                <button class="btn btn-secondary" style="padding:6px 12px; font-size:12px; flex:1" onclick="openWMFolder('output')">📂 目录</button>
              </div>
            </div>
          `).join(''));
        } else {
          safeSetHTML(list, '<div class="empty-hint">暂无已处理视频，请将视频放入待处理文件夹后点击开始。</div>');
        }
    }

    // 更新运行状态面板与操作按钮状态
    const panel = document.getElementById('wm-status-panel');
    const startBtn = document.getElementById('btn-start-wm');
    const stopBtn = document.getElementById('btn-stop-wm');
    
    if (panel) {
        if (res.is_running) {
          panel.style.display = 'block';
          const taskEl = document.getElementById('wm-current-task');
          if (taskEl) taskEl.innerText = res.current_video ? `🎬 正在处理: ${res.current_video}` : '⏳ 正在准备引擎...';
          updateWMTimer(true);
          
          if (startBtn) {
            startBtn.disabled = true;
            startBtn.innerText = '⏳ 正在处理中...';
          }
          if (stopBtn) {
            stopBtn.style.display = 'inline-flex';
          }
        } else {
          panel.style.display = 'none';
          updateWMTimer(false);
          
          if (startBtn) {
            startBtn.disabled = false;
            startBtn.innerText = '🚀 开始批量处理';
          }
          if (stopBtn) {
            stopBtn.style.display = 'none';
          }
        }
    }
  }).catch(e => console.error('refreshWMStatus error:', e));
}

let wmStartTime = null;
let wmTimerInterval = null;

function updateWMTimer(running) {
  if (running) {
    if (!wmStartTime) {
      wmStartTime = Date.now();
      wmTimerInterval = setInterval(() => {
        const elapsed = Math.floor((Date.now() - wmStartTime) / 1000);
        const mins = Math.floor(elapsed / 60).toString().padStart(2, '0');
        const secs = (elapsed % 60).toString().padStart(2, '0');
        const el = document.getElementById('wm-time-elapsed');
        if (el) el.innerText = `${mins}:${secs}`;
      }, 1000);
    }
  } else {
    wmStartTime = null;
    if (wmTimerInterval) {
      clearInterval(wmTimerInterval);
      wmTimerInterval = null;
    }
  }
}

function viewWMVideo(path) {
  api('open_file', {path: path}).catch(e => console.error('viewWMVideo error:', e));
}
