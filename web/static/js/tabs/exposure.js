// ============================================
// 曝光自动化页签 JS
// ============================================

function escapeExposureHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function escapeExposureAttr(value) {
    return escapeExposureHtml(value).replace(/`/g, '&#96;');
}

function normalizeAsrAnalysis(record) {
    const fallback = {
        type: '未分析',
        value: record && record.asr_text ? '待判定' : '无',
        directions: [],
        summary: record && record.asr_text ? '已提取文案，等待后端分析' : '暂无可分析文案',
        matched_keywords: [],
        length: record && record.asr_text ? String(record.asr_text).length : 0
    };
    return Object.assign(fallback, (record && record.asr_analysis) || {});
}

function asrConfidenceLabel(record) {
    const confidence = String((record && record.asr_confidence) || '').toLowerCase();
    const labels = { high: '高可信', medium: '中可信', low: '低可信' };
    return labels[confidence] || (record && record.asr_text ? '未标记' : '无');
}

function asrConfidenceColor(record) {
    const confidence = String((record && record.asr_confidence) || '').toLowerCase();
    return { high: '#4ade80', medium: '#60a5fa', low: '#facc15' }[confidence] || '#94a3b8';
}

function isWechatRecord(record) {
    const account = String(record && record.account || '');
    return account.includes('视频号') || account.includes('💚');
}

function hasWechatFullAudioAsr(record) {
    if (!record || !isWechatRecord(record)) return Boolean(record && record.asr_text);
    const text = String(record.asr_text || '').trim();
    const status = String(record.audio_asr_status || record.asr_status || '').toLowerCase();
    const source = String(record.asr_source_type || '').toLowerCase();
    return text.length >= 30 && (status.includes('audio_asr_extracted') || source.includes('audio')) && !source.includes('visible');
}

function asrStatusLabel(record) {
    const status = String((record && (record.audio_asr_status || record.asr_status)) || '').toLowerCase();
    const labels = {
        intercepted_only: '仅候选入库',
        attempting: '正在转写',
        trusted: '高可信文案',
        low_confidence: '低可信文案',
        rejected_mismatch: '校验拒绝',
        failed: '转写失败',
        visible_text_extracted: '仅可见字幕/OCR，非全文ASR',
        audio_record_failed: '录音失败/文件过小',
        audio_record_silent: '录音静音',
        audio_asr_unavailable: 'Whisper不可用',
        audio_asr_exception: '音频ASR异常',
        audio_asr_too_short: '音频ASR过短，已隔离',
        audio_transcribe_failed: '音频转写失败',
        asr_skipped: '未触发全文ASR'
    };
    const reason = String((record && (record.audio_asr_reason || record.asr_status_reason || record.asr_failed_reason || record.asr_unavailable_note)) || '').trim();
    const label = labels[status] || '';
    return [label, reason].filter(Boolean).join('：');
}

function renderAsrAnalysisHtml(record) {
    const analysis = normalizeAsrAnalysis(record);
    const confidenceLabel = asrConfidenceLabel(record);
    const confidenceColor = asrConfidenceColor(record);
    const sourceType = record && record.asr_source_type ? record.asr_source_type : (record && record.asr_text ? '未标记' : '无');
    const trustedText = record && record.asr_trusted_for_decision ? '参与自动决策' : '仅展示/需复核';
    const statusLabel = asrStatusLabel(record);
    const statusReason = record && record.asr_status_reason ? String(record.asr_status_reason) : '';
    const failureReason = record && record.asr_failed_reason ? String(record.asr_failed_reason) : '';
    const statusHtml = statusLabel || statusReason || failureReason
        ? `<div style="margin-top:6px; font-size:11px; color:#94a3b8; line-height:1.55;">
                状态：${escapeExposureHtml(statusLabel || '未标记')}
                ${statusReason ? `<br>说明：${escapeExposureHtml(statusReason)}` : ''}
                ${failureReason ? `<br>失败原因：${escapeExposureHtml(failureReason)}` : ''}
           </div>`
        : '';
    const relevanceKeywords = Array.isArray(record && record.asr_relevance_matched_keywords) ? record.asr_relevance_matched_keywords : [];
    const relevanceReason = record && record.asr_relevance_reason ? String(record.asr_relevance_reason) : '';
    const relevanceScore = record && record.asr_relevance_score !== undefined && record.asr_relevance_score !== ''
        ? Number(record.asr_relevance_score)
        : null;
    const relevanceHtml = relevanceKeywords.length || relevanceReason
        ? `<div style="margin-top:6px; font-size:11px; color:#94a3b8; line-height:1.55;">
                ${relevanceScore !== null && !Number.isNaN(relevanceScore) ? `相关性：${Math.round(relevanceScore * 100)}%` : '相关性：已审核'}
                ${relevanceKeywords.length ? `；命中：${escapeExposureHtml(relevanceKeywords.join('、'))}` : ''}
                ${relevanceReason ? `<br>原因：${escapeExposureHtml(relevanceReason)}` : ''}
           </div>`
        : '';
    const directions = Array.isArray(analysis.directions) && analysis.directions.length
        ? analysis.directions.map(d => `<div style="padding:7px 9px; border-radius:6px; background:rgba(96,165,250,0.08); border:1px solid rgba(96,165,250,0.16); color:#cbd5e0;">${escapeExposureHtml(d)}</div>`).join('')
        : '<div style="color:#94a3b8;">暂无明确复用方向</div>';
    const keywords = Array.isArray(analysis.matched_keywords) && analysis.matched_keywords.length
        ? analysis.matched_keywords.map(k => `<span style="display:inline-block; padding:3px 7px; border-radius:999px; background:rgba(251,146,60,0.12); color:#fdba74; margin:0 5px 6px 0;">${escapeExposureHtml(k)}</span>`).join('')
        : '<span style="color:#94a3b8;">未命中强关键词</span>';
    const valueColor = {
        '高': '#4ade80',
        '中高': '#60a5fa',
        '中': '#facc15',
        '低': '#94a3b8',
        '无': '#64748b'
    }[analysis.value] || '#cbd5e0';

    return `
        <div style="display:flex; flex-direction:column; gap:14px;">
            <div>
                <div style="font-size:11px; color:#94a3b8; margin-bottom:6px;">文案类型</div>
                <div style="font-size:15px; font-weight:700; color:#f8fafc; line-height:1.45;">${escapeExposureHtml(analysis.type)}</div>
            </div>
            <div>
                <div style="font-size:11px; color:#94a3b8; margin-bottom:6px;">沉淀价值</div>
                <div style="display:inline-flex; align-items:center; padding:5px 10px; border-radius:999px; background:rgba(255,255,255,0.06); color:${valueColor}; font-size:13px; font-weight:700;">${escapeExposureHtml(analysis.value)}</div>
            </div>
            <div>
                <div style="font-size:11px; color:#94a3b8; margin-bottom:6px;">ASR 可信度</div>
                <div style="display:flex; flex-wrap:wrap; gap:6px; align-items:center;">
                    <span style="display:inline-flex; padding:5px 10px; border-radius:999px; background:rgba(255,255,255,0.06); color:${confidenceColor}; font-size:12px; font-weight:700;">${escapeExposureHtml(confidenceLabel)}</span>
                    <span style="font-size:12px; color:${record && record.asr_trusted_for_decision ? '#4ade80' : '#facc15'};">${escapeExposureHtml(trustedText)}</span>
                </div>
                <div style="margin-top:6px; font-size:11px; color:#94a3b8; line-height:1.5;">来源：${escapeExposureHtml(sourceType)}</div>
                ${statusHtml}
                ${relevanceHtml}
            </div>
            <div>
                <div style="font-size:11px; color:#94a3b8; margin-bottom:6px;">分析摘要</div>
                <div style="font-size:12px; line-height:1.65; color:#cbd5e0;">${escapeExposureHtml(analysis.summary)}</div>
            </div>
            <div>
                <div style="font-size:11px; color:#94a3b8; margin-bottom:8px;">可复用方向</div>
                <div style="display:flex; flex-direction:column; gap:7px; font-size:12px;">${directions}</div>
            </div>
            <div>
                <div style="font-size:11px; color:#94a3b8; margin-bottom:8px;">命中关键词</div>
                <div style="font-size:11px; line-height:1.8;">${keywords}</div>
            </div>
        </div>
    `;
}

function switchExposureMode(mode) {
    const exposurePrimaryWorkflow = document.getElementById('exposurePrimaryWorkflow');
    const matrixSocialMergedWorkflow = document.getElementById('matrixSocialMergedWorkflow');
    const btnSwitchExposurePrimary = document.getElementById('btnSwitchExposurePrimary');
    const btnSwitchMatrixSocial = document.getElementById('btnSwitchMatrixSocial');
    if (!exposurePrimaryWorkflow || !matrixSocialMergedWorkflow) return;

    if (mode === 'matrix-social') {
        exposurePrimaryWorkflow.style.display = 'none';
        matrixSocialMergedWorkflow.style.display = 'block';
        if (btnSwitchExposurePrimary) btnSwitchExposurePrimary.className = 'btn btn-secondary';
        if (btnSwitchMatrixSocial) btnSwitchMatrixSocial.className = 'btn btn-primary';
        if (typeof initSocialTab === 'function') initSocialTab();
    } else {
        exposurePrimaryWorkflow.style.display = 'block';
        matrixSocialMergedWorkflow.style.display = 'none';
        if (btnSwitchExposurePrimary) btnSwitchExposurePrimary.className = 'btn btn-primary';
        if (btnSwitchMatrixSocial) btnSwitchMatrixSocial.className = 'btn btn-secondary';
    }
}

async function initExposureTab() {
    console.log('[Exposure] 初始化账号数据与智能获客中枢 (VO Unified Growth Hub)...');
    // 第一舱：自己号推流指标与客服串行
    checkSerialSchedulerStatus();
    checkExposureSchedulerStatus();
    checkChannelsExposureSchedulerStatus();
    refreshExposureLeadStats();

    // 第二舱：竞品雷达与二创资产
    loadCompetitorRadar();

    // 第三舱：公域搜索与主动获客
    if (typeof window.initActiveMiningTab === 'function') {
        try {
            window.initActiveMiningTab();
        } catch (e) {
            console.warn('[Exposure] initActiveMiningTab error:', e);
        }
    }

    // 历史与资产
    refreshExposureLogs();
    refreshExposureHistory();
    loadVideoIntelligenceDashboard();
}

// === csMVP 调度器总控 ===
async function _serialIsRunning() {
    try {
        const cur = await api('serial_scheduler_status', {});
        return !!(cur && cur.success && cur.running);
    } catch (_) {
        return false;
    }
}

async function startExposureScheduler() {
    try {
        // 串行托管中禁止独立抖音调度（与桌面互斥，也会被 API 拒绝）
        if (await _serialIsRunning()) {
            showToast('🔁 串行总控已在运行：请勿再启独立抖音调度。日常曝光由串行托管。', 'error');
            const el = document.getElementById('expoSchedulerStatus');
            if (el) {
                el.className = 'status warning';
                el.textContent = '⚠️ 串行托管中，勿独立启动';
            }
            return;
        }
        const data = await api('exposure_scheduler_start', {});
        if (data.success) {
            document.getElementById('expoSchedulerStatus').className = 'status success';
            document.getElementById('expoSchedulerStatus').textContent = data.message || '✅ 调度器已启动';
            setTimeout(checkExposureStatus, 2000);
        } else {
            document.getElementById('expoSchedulerStatus').className = 'status error';
            document.getElementById('expoSchedulerStatus').textContent = '❌ 启动失败: ' + (data.error || data.message);
        }
    } catch (e) {
        console.error('[Exposure] 启动调度器失败:', e);
    }
}

async function stopExposureScheduler() {
    try {
        const data = await api('exposure_scheduler_stop', {});
        if (data.success) {
            document.getElementById('expoSchedulerStatus').className = 'status warning';
            document.getElementById('expoSchedulerStatus').textContent = '⏹️ 调度器已停止';
            setTimeout(checkExposureStatus, 1000);
        }
    } catch (e) {
        console.error('[Exposure] 停止调度器失败:', e);
    }
}

async function checkExposureStatus() {
    checkExposureSchedulerStatus();
    checkChannelsExposureSchedulerStatus();
    refreshExposureLogs();
    refreshExposureHistory();
    checkAllExposureStatus();
    checkAllChannelsExposureStatus();
    refreshExposureLeadStats();
}

function renderOwnAccountBoard(payload) {
    const board = document.getElementById('ownAccountRows');
    if (!board) return;
    const accounts = (payload && payload.accounts) || [];
    if (!accounts.length) {
        board.innerHTML = '<span style="color:var(--dim)">暂无账号推流数据（点击上方「刷新指标」从创作者中心拉取）</span>';
        return;
    }
    board.innerHTML = accounts.map((acc) => {
        const name = escapeExposureHtml(acc.name || ('账号 ' + acc.account_id));
        if (!acc.collected) {
            const when = acc.collected_at ? '，上次记录 ' + escapeExposureHtml(acc.collected_at) : '';
            return `<div style="padding:6px 0; border-bottom:1px solid rgba(255,255,255,0.05); display:flex; justify-content:space-between">
                <span><b>${name}</b>: 待采集${when}</span>
                <span class="status info" style="font-size:10px; padding:1px 6px">等待初检</span>
            </div>`;
        }
        const isCold = !!acc.not_pushed || (Number(acc.plays || 0) < 100);
        const statusBadge = isCold
            ? '<span class="status warning" style="font-size:10px; padding:1px 6px; color:#f87171; border-color:rgba(248,113,113,0.3)">⚠️ 播放未推开 (&lt;100)</span>'
            : '<span class="status success" style="font-size:10px; padding:1px 6px">🟢 推流健康</span>';

        return `<div style="padding:8px 0; border-bottom:1px solid rgba(255,255,255,0.05); display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px">
            <div>
                <span style="font-weight:700; color:#f8fafc">${name}</span>
                <span style="font-size:11px; color:#94a3b8; margin-left:6px">(${escapeExposureHtml(acc.period || '近期')})</span>
                <div style="font-size:11.5px; color:#cbd5e1; margin-top:3px">
                    播放量 <b style="color:${isCold ? '#f87171' : '#4ade80'}">${acc.plays ?? 0}</b> ·
                    净增粉 <b>${acc.net_fans ?? 0}</b> ·
                    收到评论 <b>${acc.comments_received ?? 0}</b> ·
                    主页访问 <b>${acc.profile_visits ?? 0}</b>
                </div>
            </div>
            <div>${statusBadge}</div>
        </div>`;
    }).join('');
}

async function checkExposureSchedulerStatus() {
    try {
        const data = await api('exposure_scheduler_status', {});
        if (data.running) {
            document.getElementById('expoSchedulerStatus').className = 'status success';
            const stateLabelMap = {
                running: '执行中',
                starting: '启动中',
                sleeping: '休眠等待',
                error: '异常重试',
                unknown: '状态未知'
            };
            const stateLabel = stateLabelMap[data.scheduler_state || 'unknown'] || data.scheduler_state || '运行中';
            document.getElementById('expoSchedulerStatus').textContent = `✅ ${stateLabel} | 下次执行: ${data.next_run || '计算中...'}`;
        } else {
            document.getElementById('expoSchedulerStatus').className = 'status warning';
            document.getElementById('expoSchedulerStatus').textContent = '⏸️ 未运行';
        }
        
        renderOwnAccountBoard(data.own_account);
        // 点出去的动作，不再当作自己号的曝光
        if (data.today_stats) {
            document.getElementById('expoVideos').textContent = data.today_stats.videos || 0;
            document.getElementById('expoLikes').textContent = data.today_stats.likes || 0;
            document.getElementById('expoCollects').textContent = data.today_stats.collects || 0;
            document.getElementById('expoComments').textContent = data.today_stats.comments || 0;
        }

        // 绑定今日曝光数、点赞、收藏、评论真实数值（视频号）
        if (data.channels_today_stats) {
            const channelVideos = data.channels_today_stats.videos || 0;
            const channelNotRun = !channelVideos && (data.channels_run_label === '未跑通' || (data.exposure_anomaly_summary && data.exposure_anomaly_summary.channels_run_label === '未跑通'));
            const videosEl = document.getElementById('channelsExpoVideos');
            if (videosEl) {
                videosEl.textContent = channelNotRun ? '未跑通' : channelVideos;
                videosEl.style.color = channelNotRun ? '#fbbf24' : '#10b981';
            }
            document.getElementById('channelsExpoLikes').textContent = data.channels_today_stats.likes || 0;
            document.getElementById('channelsExpoCollects').textContent = data.channels_today_stats.collects || 0;
            document.getElementById('channelsExpoComments').textContent = data.channels_today_stats.comments || 0;
            const noteEl = document.getElementById('channelsExpoRunNote');
            if (noteEl) {
                noteEl.textContent = channelNotRun
                    ? '今日去重台账没有新记录。页面上的 0 不是已经跑通。'
                    : '今日去重台账已有新记录。';
            }
        }
        renderExposureAnomalySummary(data.exposure_anomaly_summary);
        if (typeof refreshExposureLeadStats === 'function') {
            refreshExposureLeadStats();
        }

        // 绑定抖音账号真实名称
        if (data.account_names) {
            for (let i = 1; i <= 3; i++) {
                const nameEl = document.getElementById(`expoAccName${i}`);
                if (nameEl && data.account_names[String(i)]) {
                    nameEl.textContent = data.account_names[String(i)];
                }
            }
        }

        // 绑定视频号账号真实名称
        if (data.channels_account_names) {
            for (let i = 1; i <= 1; i++) {
                const nameEl = document.getElementById(`channelsExpoAccName${i}`);
                if (nameEl && data.channels_account_names[String(i)]) {
                    nameEl.textContent = data.channels_account_names[String(i)];
                }
            }
        }
    } catch (e) {
        const el = document.getElementById('expoSchedulerStatus');
        if (el) {
            el.className = 'status info';
            el.textContent = '⚠️ 状态获取失败: ' + e.message;
        }
    }
}

function renderExposureAnomalySummary(summary) {
    if (!summary) return;
    const setText = (id, value) => {
        const el = document.getElementById(id);
        if (el) el.textContent = value;
    };
    const total = summary.asr_total || 0;
    setText('anomalySkipCount', summary.asr_skipped_no_trigger || 0);
    setText('anomalySkipDetail', `今日访问 ${total}，未达触发阈值`);
    setText('anomalyTimeoutCount', summary.asr_relevance_timeout || 0);
    setText('anomalyTimeoutDetail', '审核超时，不是主题冲突');
    setText('anomalyConflictCount', summary.asr_topic_conflict || 0);
    setText('anomalyConflictDetail', '口播和标题不是同一主题');
    setText('anomalyFailCount', summary.asr_transcription_failed || 0);
    setText('anomalyFailDetail', `低可信 ${summary.asr_low_confidence || 0}，403 ${summary.media_403_count || 0}`);
    setText('anomalyTrustedCount', summary.asr_trusted || 0);
    setText('anomalyTrustedDetail', total ? `占今日访问 ${Math.round(((summary.asr_trusted || 0) / total) * 100)}%` : '今日还没有访问');
    setText('anomalyUntrustedInteractionCount', summary.untrusted_interaction_count || 0);
    setText('anomalyUntrustedInteractionDetail', summary.untrusted_interaction_detail || ((summary.untrusted_interaction_count || 0) > 0 ? '含抖音点赞' : '今日没有无可信互动'));
}


// === 单账号曝光控制 ===
async function checkAllExposureStatus() {
    for (let i = 1; i <= 3; i++) {
        try {
            const data = await api('exposure_status', { account_id: String(i) });
            const statusEl = document.getElementById(`expoStatus${i}`);
            if (data.running) {
                statusEl.className = 'status success';
                statusEl.textContent = '🟢 后台曝光运行中...';
            } else {
                statusEl.className = 'status info';
                statusEl.textContent = '⏹️ 等待启动...';
            }
        } catch(e) {}
    }
}

async function startExposure(accountId) {
    const statusEl = document.getElementById(`expoStatus${accountId}`);
    // 串行托管时拦截单账号独立曝光
    if (await _serialIsRunning()) {
        if (statusEl) {
            statusEl.className = 'status warning';
            statusEl.textContent = '⚠️ 串行托管中';
        }
        showToast('🔁 串行总控已在运行：日常请勿独立启动抖音账号。需要排障请先停串行。', 'error');
        return;
    }
    statusEl.className = 'status info';
    statusEl.textContent = '🔄 正在启动曝光...';
    
    try {
        const data = await api('exposure_start', { account_id: accountId });
        if (data.success) {
            statusEl.className = 'status success';
            statusEl.textContent = data.message || '🟢 后台曝光已拉起';
            setTimeout(checkAllExposureStatus, 1500);
        } else {
            statusEl.className = 'status error';
            statusEl.textContent = '❌ 启动失败: ' + (data.error || '未知错误');
        }
    } catch (e) {
        statusEl.className = 'status error';
        statusEl.textContent = '❌ 启动失败: ' + e.message;
    }
}

async function stopExposure(accountId) {
    const statusEl = document.getElementById(`expoStatus${accountId}`);
    statusEl.className = 'status info';
    statusEl.textContent = '🔄 正在停止任务...';
    try {
        const data = await api('exposure_stop', { account_id: accountId });
        if (data.success) {
            statusEl.className = 'status warning';
            statusEl.textContent = '⏹️ 已停止';
            setTimeout(checkAllExposureStatus, 1500);
        }
    } catch(e) {
        statusEl.className = 'status error';
        statusEl.textContent = '❌ 停止失败';
    }
}

async function peekExposure(accountId) {
    showToast('已在本机拉起后台任务，实况画面可在系统任务管理器中查看');
}

// === 视频号曝光控制 ===
async function checkAllChannelsExposureStatus() {
    for (let i = 1; i <= 1; i++) {
        try {
            const data = await api('channels_exposure_status', { account_id: String(i) });
            const statusEl = document.getElementById(`channelsExpoStatus${i}`);
            if (statusEl) {
                if (data.running) {
                    statusEl.className = 'status success';
                    statusEl.textContent = '🟢 后台运行中...';
                } else {
                    statusEl.className = 'status info';
                    statusEl.textContent = '⏹️ 等待启动...';
                }
            }
        } catch(e) {}
    }
}

async function startChannelsExposure(accountId) {
    const statusEl = document.getElementById(`channelsExpoStatus${accountId}`);
    try {
        const current = await api('channels_exposure_status', { account_id: accountId });
        if (current.running) {
            if (statusEl) {
                statusEl.className = 'status success';
                statusEl.textContent = '🟢 已在运行，无需重复启动';
            }
            showToast(`视频号账号 ${accountId} 曝光已在运行`, 'success');
            refreshChannelsExposureRuntimeStatus(3);
            return;
        }
    } catch (_) {}
    if (await _serialIsRunning()) {
        const ok = await window.confirm(
            '串行总控正在运行。\n\n启动视频号独立账号曝光会暂停串行其它环节。\n确认补跑？\n\n日常请用串行总控。'
        );
        if (!ok) {
            if (statusEl) {
                statusEl.className = 'status warning';
                statusEl.textContent = '已取消（串行托管）';
            }
            showToast('已取消：保持串行托管', 'info');
            return;
        }
    }
    if (statusEl) {
        statusEl.className = 'status info';
        statusEl.textContent = '🔄 正在启动视频号曝光...';
    }
    
    try {
        const data = await api('channels_exposure_start', { account_id: accountId });
        if (data.success) {
            if (statusEl) {
                statusEl.className = 'status success';
                statusEl.textContent = data.message || '🟢 后台曝光已拉起';
            }
            refreshChannelsExposureRuntimeStatus(10);
        } else {
            if (statusEl) {
                statusEl.className = 'status error';
                statusEl.textContent = '❌ 启动失败: ' + (data.error || '未知错误');
            }
        }
    } catch (e) {
        if (statusEl) {
            statusEl.className = 'status error';
            statusEl.textContent = '❌ 启动失败: ' + e.message;
        }
    }
}

async function stopChannelsExposure(accountId) {
    const statusEl = document.getElementById(`channelsExpoStatus${accountId}`);
    if (statusEl) {
        statusEl.className = 'status info';
        statusEl.textContent = '🔄 正在停止视频号任务...';
    }
    try {
        const data = await api('channels_exposure_stop', { account_id: accountId });
        if (data.success) {
            if (statusEl) {
                statusEl.className = 'status warning';
                statusEl.textContent = data.message || '⏹️ 已停止';
            }
            refreshChannelsExposureRuntimeStatus(10);
        }
    } catch(e) {
        if (statusEl) {
            statusEl.className = 'status error';
            statusEl.textContent = '❌ 停止失败';
        }
    }
}

async function peekChannelsExposure(accountId) {
    showToast(`视频号账号 ${accountId} 曝光任务正在后台运行`);
}

// === 视频号 调度器总控 ===
async function startChannelsExposureScheduler() {
    const statusEl = document.getElementById('channelsExpoSchedulerStatus');
    try {
        const current = await api('channels_scheduler_status', {});
        if (current.running) {
            if (statusEl) {
                statusEl.className = 'status success';
                statusEl.textContent = '✅ 调度器已在运行，无需重复启动';
            }
            showToast('视频号曝光调度器已在运行', 'success');
            refreshChannelsExposureRuntimeStatus(3);
            return;
        }
        if (await _serialIsRunning()) {
            const ok = await window.confirm(
                '串行总控正在运行。\n\n启动「视频号独立曝光」会自动暂停串行其它环节。\n确认要补跑视频号独立曝光吗？\n\n日常日更请优先用串行总控。'
            );
            if (!ok) {
                showToast('已取消：保持串行托管', 'info');
                return;
            }
        }
        const data = await api('channels_scheduler_start', {});
        if (data.success) {
            if (statusEl) {
                statusEl.className = 'status success';
                statusEl.textContent = data.message || '✅ 调度器已启动';
            }
            refreshChannelsExposureRuntimeStatus(10);
        } else {
            if (statusEl) {
                statusEl.className = 'status error';
                statusEl.textContent = '❌ 启动失败: ' + (data.error || data.message);
            }
        }
    } catch (e) {
        console.error('[Exposure] 启动视频号调度器失败:', e);
        if (statusEl) {
            statusEl.className = 'status error';
            statusEl.textContent = '❌ 启动失败: ' + e.message;
        }
        showToast('视频号调度器启动失败：' + e.message, 'error');
    }
}

async function stopChannelsExposureScheduler() {
    try {
        const data = await api('channels_scheduler_stop', {});
        if (data.success) {
            const statusEl = document.getElementById('channelsExpoSchedulerStatus');
            if (statusEl) {
                statusEl.className = 'status warning';
                statusEl.textContent = data.message || '⏹️ 调度器已停止';
            }
            refreshChannelsExposureRuntimeStatus(10);
        }
    } catch (e) {
        console.error('[Exposure] 停止视频号调度器失败:', e);
    }
}

async function checkChannelsExposureSchedulerStatusOnly() {
    checkChannelsExposureSchedulerStatus();
    refreshExposureLogs();
    refreshExposureHistory();
}

async function checkChannelsExposureSchedulerStatus() {
    try {
        const data = await api('channels_scheduler_status', {});
        const statusEls = [
            document.getElementById('channelsExpoSchedulerStatus'),
            document.getElementById('channelsExpoPrimaryStatus')
        ].filter(Boolean);
        for (const statusEl of statusEls) {
            if (data.running) {
                statusEl.className = 'status success';
                const stateLabelMap = {
                    running: '执行中',
                    waiting: '执行中',
                    starting: '启动中',
                    sleeping: '休眠等待',
                    error: '异常重试',
                    stopped: '已停止',
                    failed: '失败',
                    unknown: '状态未知'
                };
                const stateLabel = stateLabelMap[data.scheduler_state || 'unknown'] || data.scheduler_state || '运行中';
                statusEl.textContent = `✅ ${stateLabel} | 下次执行: ${data.next_run || '计算中...'}`;
            } else {
                statusEl.className = 'status warning';
                statusEl.textContent = '⏸️ 未运行';
            }
        }
    } catch (e) {
        const statusEls = [
            document.getElementById('channelsExpoSchedulerStatus'),
            document.getElementById('channelsExpoPrimaryStatus')
        ].filter(Boolean);
        for (const statusEl of statusEls) {
            statusEl.className = 'status info';
            statusEl.textContent = '⚠️ 状态获取失败: ' + e.message;
        }
    }
}

function refreshChannelsExposureRuntimeStatus(times = 4, delayMs = 1200) {
    let count = 0;
    const tick = () => {
        checkChannelsExposureSchedulerStatus();
        checkAllChannelsExposureStatus();
        checkSerialSchedulerStatus();
        refreshExposureLogs();
        count += 1;
        if (count < times) setTimeout(tick, delayMs);
    };
    tick();
}

// === 曝光历史 ===
async function refreshExposureHistory() {
    const tbody = document.getElementById('exposureTableBody');
    const filterEl = document.getElementById('exposureHistoryPlatformFilter');
    const platform = filterEl ? filterEl.value : 'all';
    try {
        const data = await api('get_exposure_history', { platform, limit: 30 });
        if (data.success && data.records && data.records.length > 0) {
            window.currentExposureRecords = data.records;
            renderExposureHistory();
        } else {
            window.currentExposureRecords = [];
            window.filteredExposureRecords = [];
            safeSetHTML(tbody, `
                <tr><td colspan="7" style="padding:20px; text-align:center; color:var(--dim)">
                    暂无曝光历史记录
                </td></tr>`);
        }
    } catch (e) {
        console.error('[Exposure] 刷新历史失败:', e);
        safeSetHTML(tbody, `
            <tr><td colspan="7" style="padding:20px; text-align:center; color:var(--dim)">
                加载失败，请刷新重试
            </td></tr>`);
    }
}

function exposureRecordPlatform(record) {
    const account = String(record && record.account || '');
    if (account.includes('视频号') || account.includes('💚')) return 'wechat';
    if (account.includes('抖音') || account.includes('🎵')) return 'douyin';
    return 'unknown';
}

function renderExposureHistory() {
    const tbody = document.getElementById('exposureTableBody');
    if (!tbody) return;
    const records = window.currentExposureRecords || [];
    const filterEl = document.getElementById('exposureHistoryPlatformFilter');
    const platform = filterEl ? filterEl.value : 'all';
    const filtered = (platform === 'all'
        ? records
        : records.filter((record) => exposureRecordPlatform(record) === platform)).slice(0, 30);
    window.filteredExposureRecords = filtered;

    if (!filtered.length) {
        const labelMap = { all: '全部平台', douyin: '抖音', wechat: '视频号' };
        safeSetHTML(tbody, `
            <tr><td colspan="7" style="padding:20px; text-align:center; color:var(--dim)">
                ${escapeExposureHtml(labelMap[platform] || '当前筛选')}暂无曝光历史记录
            </td></tr>`);
        return;
    }

    safeSetHTML(tbody, filtered.map((r, idx) => {
        const hasFullAsr = hasWechatFullAudioAsr(r)
        let asrBadge = ''
        if (r.asr_extracted === '是' && hasFullAsr) {
            const confidenceLabel = asrConfidenceLabel(r)
            const confidenceColor = asrConfidenceColor(r)
            const decisionLabel = r.asr_trusted_for_decision ? '决策' : '复核'
            asrBadge = `
                <span style="color:${confidenceColor}; font-weight:700;">是</span>
                <span style="display:block; margin-top:3px; font-size:11px; color:${confidenceColor};">${escapeExposureHtml(confidenceLabel)}</span>
                <span style="display:block; margin-top:2px; font-size:10px; color:${r.asr_trusted_for_decision ? '#4ade80' : '#facc15'};">${decisionLabel}</span>
            `
        } else if (r.asr_extracted === '否' || isWechatRecord(r)) {
            const statusLabel = asrStatusLabel(r)
            asrBadge = `<span style="color:#f87171; font-weight:600;">否</span>${statusLabel ? `<span style="display:block; margin-top:3px; font-size:10px; color:#94a3b8; white-space:normal;">${escapeExposureHtml(statusLabel)}</span>` : ''}`
        } else {
            asrBadge = '<span style="color:var(--dim);">不适用</span>'
        }

        let titleContent = escapeExposureHtml(r.title)
        if (hasFullAsr) {
            titleContent = `<a href="javascript:void(0)" onclick="viewAsrText(${idx})" style="color:#60a5fa; text-decoration:underline; font-weight:500;" title="点击直接打开查看真实音频全文 ASR">${titleContent}</a>`
        }

        return `
            <tr>
                <td style="padding:10px; border:1px solid #334155; white-space:nowrap;">${escapeExposureHtml(r.time)}</td>
                <td style="padding:10px; border:1px solid #334155; white-space:nowrap;">${escapeExposureHtml(r.account)}</td>
                <td style="padding:10px; border:1px solid #334155; white-space:nowrap;">${escapeExposureHtml(r.author || '-')}</td>
                <td style="padding:10px; border:1px solid #334155; white-space:normal; word-break:break-word; line-height:1.55;" title="${escapeExposureHtml(r.title)}">
                    ${titleContent}
                </td>
                <td style="padding:10px; border:1px solid #334155; white-space:nowrap;">${escapeExposureHtml(r.publish_date || '-')}</td>
                <td style="padding:10px; border:1px solid #334155; white-space:nowrap; text-align:center;">${asrBadge}</td>
                <td style="padding:10px; border:1px solid #334155; white-space:nowrap;">${escapeExposureHtml(r.actions)}</td>
            </tr>
        `
    }).join(''));
}

function openExposureHistory() {
    api('open_file', { path: '~/csMVP' });
}

function setIntelText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
}

function reviewStatusLabel(status) {
    return ({ auto_pass: '自动通过', need_human: '待人工复核', rejected: '拒绝/归档' })[status] || status || '-';
}

async function loadVideoIntelligenceDashboard() {
    try {
        const assetRes = await api('intelligence_list_assets', { limit: 50 });
        const artifactRes = await api('intelligence_list_artifacts', { limit: 50 });
        const assets = (assetRes && assetRes.assets) || [];
        const artifacts = (artifactRes && artifactRes.artifacts) || [];
        window.exposureIntelArtifacts = artifacts;
        // 过滤：只显示有完整ASR全文的情报资产
        const visibleAssets = assets.filter(a => a.full_transcript_available);
        setIntelText('intelAssetCount', assets.length);
        setIntelText('intelAutoPassCount', visibleAssets.filter(a => a.review_status === 'auto_pass').length);
        setIntelText('intelNeedHumanCount', visibleAssets.filter(a => a.review_status === 'need_human').length);
        setIntelText('intelHighValueCount', visibleAssets.filter(a => Number(a.business_value_score || 0) >= 75).length);
        setIntelText('intelArtifactCount', artifacts.filter(a => a.publishable && !a.reviewed).length);
        const statusEl = document.getElementById('videoIntelligenceStatus');
        if (statusEl) statusEl.textContent = `已加载 ${assets.length} 条总情报，表格显示 ${visibleAssets.length} 条有完整ASR全文；飞书发布坚持 final+审核门禁，调试/OCR中间过程不推送。`;
        renderExposureArtifactList(artifacts);
        const tbody = document.getElementById('videoIntelligenceTableBody');
        if (!tbody) return;
        if (!visibleAssets.length) {
            safeSetHTML(tbody, '<tr><td colspan="6" style="padding:16px;text-align:center;color:var(--dim)">暂无完整ASR全文的情报资产</td></tr>');
            return;
        }
        safeSetHTML(tbody, visibleAssets.slice(0, 20).map(a => {
            const topics = Array.isArray(a.topics) ? a.topics : []
            const topicText = a.topic_text || topics.map(t => '#' + t).join(' ')
            const asrFullText = a.asr_clean_text || a.merged_transcript || a.summary || ''
            return `
            <tr>
                <td style="padding:8px; border:1px solid #334155; min-width:260px; word-break:break-word; line-height:1.55">
                    <div style="font-weight:700;color:#e2e8f0">${escapeExposureHtml(a.title || '无标题')}</div>
                    <div style="margin-top:5px;color:#60a5fa;font-size:11px">${escapeExposureHtml(topicText || '无话题')}</div>
                </td>
                <td style="padding:8px; border:1px solid #334155; white-space:nowrap">${escapeExposureHtml(a.content_type || '-')}</td>
                <td style="padding:8px; border:1px solid #334155; white-space:nowrap; color:${Number(a.business_value_score || 0) >= 75 ? '#fb923c' : '#cbd5e0'}; font-weight:700">${escapeExposureHtml(a.business_value_score || 0)}</td>
                <td style="padding:8px; border:1px solid #334155; white-space:nowrap">${escapeExposureHtml(reviewStatusLabel(a.review_status))}</td>
                <td style="padding:8px; border:1px solid #334155; min-width:520px; max-width:760px; vertical-align:top">
                    <details style="line-height:1.6; word-break:break-word">
                        <summary style="cursor:pointer; list-style:none; outline:none;">
                            <div style="display:flex; align-items:flex-start; gap:6px">
                                <span class="asr-toggle-arrow" style="color:#60a5fa; font-size:12px; flex:0 0 auto; transition:transform 0.15s ease; user-select:none">▶</span>
                                <div style="display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; white-space:normal; color:#cbd5e0; font-size:12.5px">${escapeExposureHtml(asrFullText)}</div>
                            </div>
                        </summary>
                        <div style="margin-top:6px; padding:8px 10px; background:rgba(15,23,42,0.55); border-left:2px solid #60a5fa; border-radius:4px; white-space:pre-wrap; color:#e2e8f0; font-size:12.5px">${escapeExposureHtml(asrFullText)}</div>
                    </details>
                </td>
                <td style="padding:8px; border:1px solid #334155; min-width:160px; color:#94a3b8; line-height:1.55">
                    ${escapeExposureHtml(a.transcript_source || '-')}
                    ${a.transcript_gate_reason ? `<div style="font-size:10px;color:#64748b;margin-top:4px">${escapeExposureHtml(a.transcript_gate_reason)}</div>` : ''}
                </td>
                <td style="padding:8px; border:1px solid #334155; white-space:nowrap">
                    ${(a.business_value_score || 0) >= 70 && a.review_status !== 'rejected' ?
                        `<button class="btn btn-primary" onclick="sendIntelligenceToContentFactory('${escapeExposureAttr(a.record_id || '')}')" style="padding:3px 6px; font-size:11px">🎬 生成视频</button>`
                        : '<span style="color:#64748b;font-size:11px">-</span>'}
                </td>
            </tr>`
        }).join(''));
    } catch (e) {
        const statusEl = document.getElementById('videoIntelligenceStatus');
        if (statusEl) statusEl.textContent = `情报面板加载失败：${e.message || e}`;
    }
}

function renderExposureArtifactList(artifacts) {
    const box = document.getElementById('videoIntelligenceArtifactList');
    if (!box) return;
    const publishable = (artifacts || []).filter(a => a && a.publishable);
    if (!publishable.length) {
        safeSetHTML(box, '<div style="padding:10px;border:1px dashed rgba(148,163,184,0.35);border-radius:8px;color:#94a3b8;font-size:12px">暂无 final 报告产物。点击“处理今日曝光”后生成可审核日报。</div>');
        return;
    }
    safeSetHTML(box, publishable.map(a => {
        const reviewed = Boolean(a.reviewed)
        const fileName = String(a.path || '').split('/').pop() || 'final_report.md'
        return `
            <div style="display:flex;justify-content:space-between;gap:12px;align-items:center;padding:10px;border:1px solid rgba(96,165,250,0.22);border-radius:8px;background:rgba(15,23,42,0.55)">
                <div style="min-width:0;line-height:1.6">
                    <div style="font-weight:700;color:#e2e8f0;font-size:12px">📄 ${escapeExposureHtml(fileName)}</div>
                    <div style="font-size:11px;color:#94a3b8;word-break:break-all">${escapeExposureHtml(a.artifact_id || '')} · ${escapeExposureHtml(a.artifact_type || '')} · ${reviewed ? '已审核' : '待审核'}</div>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end">
                    <button class="btn btn-secondary" onclick="reviewExposureArtifact('${escapeExposureAttr(a.artifact_id || '')}')" style="padding:4px 9px;font-size:11px">✅ 审核</button>
                    <button class="btn btn-primary" onclick="publishExposureArtifactToFeishu('${escapeExposureAttr(a.artifact_id || '')}')" style="padding:4px 9px;font-size:11px">🚀 推飞书</button>
                </div>
            </div>`
    }).join(''));
}

async function processExposureIntelligence() {
    const statusEl = document.getElementById('videoIntelligenceStatus');
    if (statusEl) statusEl.textContent = '正在处理曝光历史：全文提炼、基础复核、生成本地报告产物...';
    try {
        const res = await api('intelligence_process_exposure', { limit: 80 });
        if (res && res.success) {
            if (statusEl) statusEl.textContent = `处理完成：${res.processed || 0} 条，自动通过 ${res.auto_pass || 0} 条，待复核 ${res.need_human || 0} 条，高价值 ${res.high_value || 0} 条。`;
            await loadVideoIntelligenceDashboard();
        } else {
            if (statusEl) statusEl.textContent = `处理失败：${(res && (res.error || res.message)) || '未知错误'}`;
        }
    } catch (e) {
        if (statusEl) statusEl.textContent = `处理异常：${e.message || e}`;
    }
}

async function reviewExposureArtifact(artifactId) {
    const statusEl = document.getElementById('videoIntelligenceStatus');
    if (!artifactId) return;
    if (statusEl) statusEl.textContent = '正在审核通过曝光情报 final 产物...';
    try {
        const res = await api('intelligence_review_artifact', { artifact_id: artifactId, approve: true });
        if (res && res.success) {
            if (statusEl) statusEl.textContent = '审核通过：该 final 产物已允许进入飞书同步门禁。';
            await loadVideoIntelligenceDashboard();
        } else {
            if (statusEl) statusEl.textContent = `审核失败：${(res && (res.error || res.message)) || '未知错误'}`;
        }
    } catch (e) {
        if (statusEl) statusEl.textContent = `审核异常：${e.message || e}`;
    }
}

async function publishExposureArtifactToFeishu(artifactId) {
    const statusEl = document.getElementById('videoIntelligenceStatus');
    const spaceInput = document.getElementById('feishuSpaceId');
    const spaceId = spaceInput ? spaceInput.value.trim() : '';
    if (!artifactId) return;
    if (statusEl) statusEl.textContent = '正在同步曝光情报 final 报告到飞书知识库...';
    try {
        const res = await api('intelligence_publish_feishu', { artifact_id: artifactId, space_id: spaceId });
        if (res && res.success) {
            if (statusEl) statusEl.textContent = `已同步飞书知识库：${res.doc_token || res.message || '成功'}`;
            await loadVideoIntelligenceDashboard();
            if (typeof loadLocalWikiReports === 'function') loadLocalWikiReports();
            if (typeof loadFeishuWikiNodes === 'function') loadFeishuWikiNodes();
        } else {
            if (statusEl) statusEl.textContent = `同步失败：${(res && (res.error || res.message || res.error_code)) || '未知错误'}`;
        }
    } catch (e) {
        if (statusEl) statusEl.textContent = `同步异常：${e.message || e}`;
    }
}

async function sendIntelligenceToContentFactory(recordId) {
    const asset = window.exposureIntelAssets ? 
        window.exposureIntelAssets.find(a => a.record_id === recordId) : null;
    
    if (!asset) {
        showToast('找不到情报资产', 'error');
        return;
    }
    
    // 提取内容
    const title = asset.title || asset.summary || '农业资讯';
    const copywriting = asset.asr_clean_text || asset.merged_transcript || asset.summary || '';
    const topic = asset.topic_text || (Array.isArray(asset.topics) ? asset.topics.map(t => '#' + t).join(' ') : '');
    const coreTopic = asset.core_topic || asset.content_type || '农业';
    
    try {
        const res = await api('intelligence_send_to_fast_mix', {
            record_id: recordId,
            title: title,
            copywriting: copywriting,
            topic: topic,
            core_topic: coreTopic
        });
        
        if (res && res.success) {
            showToast(`✅ 已创建混剪任务 #${res.job_id}，跳转到内容工厂`, 'success');
            // 自动切换到内容工厂标签
            switchTab('content-factory');
        } else {
            showToast(`❌ 创建失败: ${res.error || '未知错误'}`, 'error');
        }
    } catch (e) {
        showToast(`请求异常: ${e.message}`, 'error');
    }
}

let currentExposureLogPlatform = null;
let exposureLogsRefreshing = false;

// === 日志刷新 ===
async function refreshExposureLogs() {
    if (exposureLogsRefreshing) return;
    const consoleEl = document.getElementById('exposureConsole');
    const platformEl = document.getElementById('logPlatformSelect');
    const platform = platformEl ? platformEl.value : 'douyin';
    if (!consoleEl) return;

    exposureLogsRefreshing = true;
    const nearBottom = consoleEl.scrollHeight - consoleEl.scrollTop <= consoleEl.clientHeight + 50;
    try {
        if (!consoleEl.textContent.trim() || consoleEl.textContent.includes('等待任务启动')) {
            consoleEl.textContent = '正在读取曝光日志...';
        }
        const res = await api('get_exposure_logs', { platform });
        if (res && res.success) {
            const logs = res.logs || '暂无日志...';
            consoleEl.textContent = logs;
            currentExposureLogPlatform = platform;
            consoleEl.title = res.path ? `日志文件：${res.path}` : '';
            if (nearBottom) consoleEl.scrollTop = consoleEl.scrollHeight;
        } else {
            consoleEl.textContent = `读取日志失败：${(res && res.error) || '未知错误'}`;
        }
    } catch (e) {
        console.error('[Exposure] refresh logs failed', e);
        consoleEl.textContent = `读取日志异常：${e.message || e}`;
    } finally {
        exposureLogsRefreshing = false;
    }
}

// 5秒定时轮询：仅当前页签可见时打 /api
setInterval(() => {
    const visible = (typeof isStudioSubTabVisible === 'function')
        ? (isStudioSubTabVisible('voa-exposure') || isStudioSubTabVisible('exposure-automation'))
        : false;
    if (!visible) return;
    checkSerialSchedulerStatus();
    checkExposureSchedulerStatus();
    checkChannelsExposureSchedulerStatus();
    checkAllExposureStatus();
    checkAllChannelsExposureStatus();
    refreshExposureLogs();
    if (typeof refreshExposureLeadStats === 'function') {
        refreshExposureLeadStats();
    }
}, 5000);

// === ASR 文本弹窗查看与复制 ===
function viewAsrText(idx) {
    const r = window.filteredExposureRecords && window.filteredExposureRecords[idx];
    if (!r) return;
    const title = r.title || '无标题';
    const hasFullAsr = hasWechatFullAudioAsr(r);
    const unavailableNote = r.asr_unavailable_note || r.asr_status_reason || r.asr_failed_reason || '未产出真实音频全文 ASR';
    const asrText = hasFullAsr ? r.asr_text : `未产出真实音频全文 ASR：${unavailableNote}`;
    const analysisHtml = renderAsrAnalysisHtml(r);
    
    let modal = document.getElementById('asrTextModal');
    if (!modal) {
        modal = document.createElement('div');
        modal.id = 'asrTextModal';
        modal.style.cssText = `
            position: fixed;
            top: 0; left: 0; width: 100%; height: 100%;
            background: rgba(15, 23, 42, 0.8);
            display: flex; align-items: center; justify-content: center;
            z-index: 10000; backdrop-filter: blur(8px);
            opacity: 0; transition: opacity 0.25s ease;
        `;
        safeSetHTML(modal, `
            <div style="
                background: #1e293b
                border: 1px solid rgba(255, 255, 255, 0.1)
                border-radius: 16px
                width: 92%; max-width: 860px; max-height: 82%
                display: flex; flex-direction: column
                box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.5)
                transform: scale(0.95); transition: transform 0.25s ease
            ">
                <div style="padding: 18px 24px; border-bottom: 1px solid rgba(255,255,255,0.08); display: flex; justify-content: space-between; align-items: center;">
                    <h3 style="margin: 0; color: #fb923c; font-size: 15px; font-weight: 600; line-height: 1.4; padding-right: 15px;" id="asrModalTitle"></h3>
                    <button onclick="closeAsrModal()" style="background: none; border: none; color: #94a3b8; cursor: pointer; font-size: 24px; padding: 0; line-height: 1;">&times;</button>
                </div>
                <div style="display:grid; grid-template-columns: 240px minmax(0, 1fr); min-height:0; overflow:hidden;">
                    <aside style="padding:20px; border-right:1px solid rgba(255,255,255,0.08); background:rgba(15,23,42,0.45); overflow-y:auto;" id="asrModalAnalysis"></aside>
                    <div style="padding: 24px; overflow-y: auto; color: #e2e8f0; font-size: 13.5px; line-height: 1.75; white-space: pre-wrap; word-break: break-all;" id="asrModalContent"></div>
                </div>
                <div style="padding: 16px 24px; border-top: 1px solid rgba(255,255,255,0.08); display: flex; justify-content: flex-end; gap: 10px;">
                    <button class="btn btn-secondary" onclick="copyAsrText()" style="padding: 6px 16px; font-size: 11px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.1); background: rgba(255,255,255,0.05); color:#e2e8f0; cursor:pointer;">📋 复制全文</button>
                    <button class="btn btn-primary" onclick="closeAsrModal()" style="padding: 6px 16px; font-size: 11px; border-radius: 6px; background: linear-gradient(135deg,#f97316,#fb923c); border:none; color:white; cursor:pointer; font-weight:600;">关闭</button>
                </div>
            </div>
        `);
        document.body.appendChild(modal);
        
        window.closeAsrModal = function() {
            modal.style.opacity = '0';
            modal.querySelector('div').style.transform = 'scale(0.95)';
            setTimeout(() => { modal.style.display = 'none'; }, 250);
        };
        
        window.copyAsrText = function() {
            const text = document.getElementById('asrModalContent').innerText;
            navigator.clipboard.writeText(text).then(() => {
                showToast('📋 成功复制 ASR 全文到剪贴板！');
            }).catch(() => {
                showToast('❌ 复制失败，请手动选择复制');
            });
        };
        
        modal.onclick = function(e) {
            if (e.target === modal) closeAsrModal();
        };
    }
    
    document.getElementById('asrModalTitle').innerText = `${hasFullAsr ? '📖 真实音频全文 ASR：' : '🛡️ 未产出全文 ASR：'}${title}`;
    safeSetHTML(document.getElementById('asrModalAnalysis'), analysisHtml);
    document.getElementById('asrModalContent').innerText = asrText;
    
    modal.style.display = 'flex';
    modal.offsetHeight; // reflow
    modal.style.opacity = '1';
    modal.querySelector('div').style.transform = 'scale(1)';
}

// ============================================
// 串行调度总控 - 前端JS
// ============================================
async function startSerialScheduler() {
    try {
        // 先查一次状态：串行调度已在运行时，防重复调度机制会让新进程自退，界面看不出变化，
        // 容易被误以为"启动失败/没反应"。这里主动检测并明确提示。
        try {
            const cur = await api('serial_scheduler_status', {});
            if (cur && cur.success && cur.running) {
                const st = cur.status || {};
                const stageLabel = st.stage_label || st.current_stage || '运行中';
                const pausedTip = st.paused ? '（当前被视频号曝光临时暂停，停止曝光后自动恢复）' : '';
                const el = document.getElementById('serialSchedulerStatus');
                if (el) {
                    el.className = 'status success';
                    el.textContent = '✅ 已在运行中';
                }
                showToast(`✅ 串行调度已在运行中，当前阶段：${stageLabel}${pausedTip}，无需重复启动`);
                checkSerialSchedulerStatus();
                return;
            }
        } catch (_) { /* 查询失败就继续走正常启动 */ }

        const data = await api('serial_scheduler_start', {});
        if (data.success) {
            document.getElementById('serialSchedulerStatus').className = 'status success';
            document.getElementById('serialSchedulerStatus').textContent = '✅ 启动中...';
            showToast(data.message || '串行调度已启动');
            setTimeout(() => {
                checkSerialSchedulerStatus();
                checkExposureSchedulerStatus();
                checkAllExposureStatus();
            }, 1200);
            setTimeout(() => {
                checkSerialSchedulerStatus();
                checkExposureSchedulerStatus();
                checkAllExposureStatus();
            }, 4000);
        } else {
            document.getElementById('serialSchedulerStatus').className = 'status error';
            document.getElementById('serialSchedulerStatus').textContent = '❌ 启动失败';
            showToast(data.error || data.message);
        }
    } catch (e) {
        console.error('[Serial] 启动失败:', e);
        showToast('启动失败: ' + e.message);
    }
}

async function stopSerialScheduler() {
    try {
        const data = await api('serial_scheduler_stop', {});
        if (data.success) {
            document.getElementById('serialSchedulerStatus').className = 'status warning';
            document.getElementById('serialSchedulerStatus').textContent = '⏸️ 已停止';
            showToast(data.message || '串行调度已停止');
            setTimeout(checkSerialSchedulerStatus, 1000);
        }
    } catch (e) {
        console.error('[Serial] 停止失败:', e);
        showToast('停止失败: ' + e.message);
    }
}

async function checkSerialSchedulerStatus() {
    try {
        const data = await api('serial_scheduler_status', {});
        const statusEl = document.getElementById('serialSchedulerStatus');
        const detailEl = document.getElementById('serialSchedulerDetail');
        if (!statusEl) return;

        if (data.running) {
            statusEl.className = 'status success';
            const stageText = (data.status && (data.status.stage_label || data.status.normalized_stage)) || '运行中';
            const accountText = data.status && data.status.active_account_label ? ` · ${data.status.active_account_label}` : '';
            if (data.status && data.status.paused) {
                statusEl.className = 'status warning';
                statusEl.textContent = `⏸️ ${stageText}${accountText}`;
            } else {
                statusEl.textContent = `✅ ${stageText}${accountText}`;
            }
        } else if (data.offline_alert) {
            statusEl.className = 'status error';
            statusEl.textContent = '🚨 离线停摆';
        } else {
            statusEl.className = 'status warning';
            statusEl.textContent = '⏸️ 未运行';
        }
        
        if (data.status && data.status.current_stage) {
            const stageLabelMap = {
                douyin_exposure: '抖音曝光',
                douyin_reply: '抖音回复',
                wechat_reply: '视频号回复',
                SLEEPING: '非运行时段休眠'
            };
            const rawStage = String(data.status.current_stage || '');
            const normalizedStage = rawStage
                .replace(/^SKIPPED_/, '')
                .replace(/^SWITCHING_PAUSED_/, '')
                .replace(/^SWITCHING_/, '')
                .replace(/^PAUSED_/, '');
            const stageLabel = stageLabelMap[normalizedStage] || normalizedStage || rawStage;
            let prefix = '当前阶段';
            if (rawStage.startsWith('SKIPPED_')) prefix = '刚跳过';
            if (rawStage.startsWith('SWITCHING_')) prefix = '切换中';
            if (rawStage.startsWith('PAUSED_')) prefix = '已暂停';
            let detail = `${prefix}: ${stageLabel}`;
            if (data.status.next_run_time) {
                detail += ` | 下一阶段: ${new Date(data.status.next_run_time).toLocaleString('zh-CN')}`;
            }
            if (data.status.detail) {
                detail += ` | ${data.status.detail}`;
            }
            if (data.status.active_account_label) {
                detail += ` | 当前账号: ${data.status.active_account_label}`;
            }
            if (data.status.active_detail) {
                detail += ` | ${data.status.active_detail}`;
            }
            if (data.status.account_progress) {
                const progress = data.status.account_progress;
                const done = progress.completed_videos ?? '';
                const target = progress.target_videos ?? '';
                if (done !== '' || target !== '') {
                    detail += ` | 进度: ${done || 0}/${target || '?'}`;
                }
                if (progress.channel) {
                    detail += ` | 频道: ${progress.channel}`;
                }
            }
            if (data.status.paused) {
                detail += ' | ⏸️ 已暂停';
            }
            if (detailEl) detailEl.textContent = detail;
        } else if (detailEl) {
            detailEl.textContent = data.raw_status || '无详细状态';
        }

        // 串行卡片标题旁 live 状态 + 排障区按钮弱化（全页仅一处串行主入口）
        const live = document.getElementById('serialOrchestrationLive');
        const badge = document.getElementById('independentExposureBadge');
        if (live) {
            if (data.running) {
                const st = data.status || {};
                const stage = st.stage_label || st.current_stage || '运行中';
                live.textContent = `✅ 运行中 · ${stage}`;
                live.style.color = '#86efac';
            } else {
                live.textContent = '⏸️ 未运行 · 请点下方启动';
                live.style.color = '#fbbf24';
            }
        }
        if (badge) {
            if (data.running) {
                badge.textContent = '串行托管中 · 独立启动已限制';
                badge.style.color = '#86efac';
                badge.style.borderColor = 'rgba(134,239,172,0.45)';
            } else {
                badge.textContent = '串行未运行 · 仍建议先启串行';
                badge.style.color = '#fbbf24';
                badge.style.borderColor = 'rgba(251,191,36,0.45)';
            }
        }
        // 弱化所有「启动」类独立入口（不含停止/实况/状态）
        document.querySelectorAll('#independentExposurePanel button.btn-primary').forEach((btn) => {
            const oc = btn.getAttribute('onclick') || '';
            if (!/startExposure|startChannelsExposure|startExposureScheduler|startChannelsExposureScheduler/.test(oc)) {
                return;
            }
            if (data.running) {
                btn.title = '串行总控托管中：日常请勿独立启动（排障需确认/可能被拦截）';
                btn.style.opacity = '0.5';
            } else {
                btn.title = '';
                btn.style.opacity = '';
            }
        });
    } catch (e) {
        console.error('[Serial] 状态获取失败:', e);
        document.getElementById('serialSchedulerDetail').textContent = '状态获取失败: ' + e.message;
    }
}

async function refreshSerialSchedulerStatus() {
    const btn = document.getElementById('btnRefreshSerialStatus');
    const oldText = btn ? btn.textContent : '';
    if (btn) {
        btn.disabled = true;
        btn.textContent = '刷新中...';
    }
    try {
        await Promise.all([
            checkSerialSchedulerStatus(),
            checkExposureSchedulerStatus(),
            checkChannelsExposureSchedulerStatus(),
            checkAllExposureStatus(),
            checkAllChannelsExposureStatus(),
            refreshExposureLeadStats()
        ]);
        refreshExposureHistory();
        refreshExposureLogs();
        if (typeof showToast === 'function') showToast('账号与调度状态已刷新');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = oldText || '刷新状态';
        }
    }
}

window.destroyExposureTab = function() {
};

// ============================================
// 曝光高意向线索捕获与转化 (CC联通) - 前端JS
// ============================================
async function refreshExposureLeadStats() {
    try {
        const res = await api('exposure_get_lead_stats', {});
        if (!res || !res.success) return;
        const nested = res.stats && (res.stats.total_leads != null || res.stats.douyin_leads != null) ? res.stats : null;
        const stats = nested || res;

        const douyinLeads = stats.douyin_leads || 0;
        const wechatLeads = stats.wechat_leads || 0;
        const totalLeads = stats.total_leads || 0;
        const withContact = stats.with_contact || 0;

        const elDy = document.getElementById('expoLeads');
        if (elDy) elDy.textContent = douyinLeads;

        const elWx = document.getElementById('channelsExpoLeads');
        if (elWx) elWx.textContent = wechatLeads;

        const elTotalBadge = document.getElementById('ccLeadTotalBadge');
        if (elTotalBadge) elTotalBadge.textContent = totalLeads;

        const elContactBadge = document.getElementById('ccLeadContactBadge');
        if (elContactBadge) elContactBadge.textContent = withContact;
    } catch (e) {
        console.warn('[Exposure] 获取线索统计失败:', e);
    }
}

async function syncExposureLeadsToCC() {
    const btn = document.getElementById('btnSyncExposureLeads');
    const oldText = btn ? btn.textContent : '';
    if (btn) {
        btn.disabled = true;
        btn.textContent = '🔄 同步中...';
    }
    try {
        const res = await api('exposure_sync_leads_to_cc', { max_records: 50 });
        if (res && res.success) {
            const r = res.result || {};
            const appended = r.new_leads_appended ?? 0;
            const found = r.leads_found ?? 0;
            if (typeof showToast === 'function') {
                showToast(`✅ 意向线索同步完成：扫描发现 ${found} 条，新增入库 ${appended} 条线索至微信客户池！`);
            }
            refreshExposureLeadStats();
        } else {
            const err = res ? (res.error || res.message) : '未知错误';
            if (typeof showToast === 'function') showToast(`❌ 同步失败: ${err}`);
        }
    } catch (e) {
        console.error('[Exposure] 同步意向线索异常:', e);
        if (typeof showToast === 'function') showToast('同步异常: ' + e.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = oldText || '⚡ 立即扫描并同步至微信客户池';
        }
    }
}

window.refreshExposureLeadStats = refreshExposureLeadStats;
window.syncExposureLeadsToCC = syncExposureLeadsToCC;

// ============================================
// 第二舱：竞品情报与爆款选题雷达 (Plan A) 前端逻辑
// ============================================
async function loadCompetitorRadar() {
    const badge = document.getElementById('radarStatusBadge');
    const tableBody = document.getElementById('radarAssetsTableBody');
    const countEl = document.getElementById('radarAssetsCount');
    const leadsTableBody = document.getElementById('radarLeadsTableBody');
    const leadsCountEl = document.getElementById('radarLeadsCount');

    if (badge) {
        badge.className = 'status info';
        badge.textContent = '获取雷达数据中...';
    }
    try {
        const res = await api('get_competitor_radar', {});
        if (!res || !res.success) {
            if (badge) {
                badge.className = 'status warning';
                badge.textContent = '雷达就绪';
            }
            return;
        }
        const radar = res.radar || {};
        const assets = res.recent_assets || [];
        const leads = res.competitor_leads || radar.competitor_leads || [];

        window.cachedRadarAssets = assets;
        window.cachedRadarLeads = leads;

        // 绑定雷达状态
        if (badge) {
            badge.className = 'status success';
            const scanTime = radar.timestamp ? ('上次巡检: ' + String(radar.timestamp)) : (radar.scan_time ? ('上次巡检: ' + String(radar.scan_time).split('T')[0]) : '15+抖音 / 23+视频号已接入');
            badge.textContent = `🟢 ${scanTime}`;
        }

        // 1. 渲染洞察卡片 (如果后端 radar 中有 insights)
        if (radar.insights && Array.isArray(radar.insights) && radar.insights.length > 0) {
            const cardsContainer = document.getElementById('radarInsightsCards');
            if (cardsContainer) {
                cardsContainer.innerHTML = radar.insights.map(item => `
                    <div style="background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.06); border-radius:10px; padding:12px">
                        <div style="font-size:13px; font-weight:700; color:#fbbf24; margin-bottom:4px">🎯 ${escapeExposureHtml(item.title || '核心洞察')}</div>
                        <div style="font-size:12px; color:#cbd5e1; line-height:1.5">${escapeExposureHtml(item.data || item.summary || item.content || '')}</div>
                        ${item.action ? `<div style="font-size:11px; color:#34d399; margin-top:4px">💡 策略建议：${escapeExposureHtml(item.action)}</div>` : ''}
                    </div>
                `).join('');
            }
        }

        // 2. 渲染高意向热评截流池
        if (leadsCountEl) leadsCountEl.textContent = `捕获高意向客资 ${leads.length} 条`;
        if (leadsTableBody) {
            if (!leads.length) {
                leadsTableBody.innerHTML = `<tr><td colspan="5" style="text-align:center; padding:18px; color:var(--dim)">暂无评论区截流客资，执行雷达巡检将自动提取求租问询</td></tr>`;
            } else {
                leadsTableBody.innerHTML = leads.map((lead, idx) => {
                    const author = lead.author || lead.nickname || '潜客';
                    const phone = lead.phone || '未直接留号';
                    const content = lead.content || '';
                    const sourceAuthor = lead.source_author || '竞品作者';
                    const videoTitle = lead.video_title || '竞品热门视频';
                    const intent = lead.intent || '高意向·求租流转';
                    const isSynced = Boolean(lead.is_synced_to_cc);

                    // 高亮关键词
                    let highlightedContent = escapeExposureHtml(content);
                    const keywords = ['租金', '多少钱', '怎么租', '在哪个镇', '求联系', '大棚', '果园', '水电路', '连片', '出租', '流转', '土地'];
                    keywords.forEach(kw => {
                        const reg = new RegExp(kw, 'g');
                        highlightedContent = highlightedContent.replace(reg, `<span style="color:#fbbf24; font-weight:700; text-decoration:underline">${kw}</span>`);
                    });

                    return `
                        <tr style="border-bottom:1px solid rgba(255,255,255,0.05)">
                            <td style="padding:10px 12px">
                                <div style="font-weight:600; color:#f8fafc">${escapeExposureHtml(author)}</div>
                                <div style="font-size:11px; color:${phone !== '未直接留号' ? '#38bdf8' : '#94a3b8'}">
                                    ${phone !== '未直接留号' ? '📱 ' + escapeExposureHtml(phone) : '💬 评论留言'}
                                </div>
                            </td>
                            <td style="padding:10px 12px; color:#e2e8f0; line-height:1.5; font-size:12px">
                                <div>${highlightedContent}</div>
                            </td>
                            <td style="padding:10px 12px">
                                <div style="font-size:11px; color:#93c5fd; font-weight:600">${escapeExposureHtml(sourceAuthor)}</div>
                                <div style="font-size:11px; color:#94a3b8; max-width:180px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="${escapeExposureHtml(videoTitle)}">
                                    ${escapeExposureHtml(videoTitle)}
                                </div>
                            </td>
                            <td style="padding:10px 12px">
                                <span style="display:inline-block; padding:2px 6px; border-radius:4px; font-size:10.5px; background:rgba(245,158,11,0.15); color:#f59e0b; border:1px solid rgba(245,158,11,0.3)">
                                    ${escapeExposureHtml(intent)}
                                </span>
                            </td>
                            <td style="padding:10px 12px; text-align:center">
                                <div style="display:flex; gap:6px; justify-content:center">
                                    <button class="btn btn-secondary" id="btnSyncCc_${idx}" onclick="pushCompetitorLeadToCc(${idx})" style="padding:3px 7px; font-size:11px; background:${isSynced ? 'rgba(100,116,139,0.2)' : 'rgba(16,185,129,0.15)'}; color:${isSynced ? '#94a3b8' : '#34d399'}; border-color:${isSynced ? '#475569' : 'rgba(16,185,129,0.3)'}">
                                        ${isSynced ? '✅ 已推CC' : '📥 转入CC'}
                                    </button>
                                    <button class="btn btn-secondary" onclick="copyCompetitorReply(${idx})" style="padding:3px 7px; font-size:11px">
                                        💬 话术
                                    </button>
                                </div>
                            </td>
                        </tr>
                    `;
                }).join('');
            }
        }

        // 3. 渲染资产列表 (含四段式骨架与黑马爆发指数)
        if (countEl) countEl.textContent = `口播骨架与资产 ${assets.length} 条`;
        if (tableBody) {
            if (!assets.length) {
                tableBody.innerHTML = `<tr><td colspan="4" style="text-align:center; padding:20px; color:var(--dim)">暂无雷达沉淀资产，点击「立即执行轻量巡检」启动</td></tr>`;
                return;
            }
            tableBody.innerHTML = assets.map((item, idx) => {
                const author = item.author || item.account || '标杆创作者';
                const category = item.category || '土地流转';
                const title = item.title || item.video_title || '农村土地流转政策与实操';
                const outburst = item.outburst_score || { score: 1.0, tag: '⚡ 稳健内容', badge_color: '#3b82f6' };
                const skeleton = item.script_skeleton || {
                    hook: item.title || '',
                    problem: '合同不合规、地类红线风险与租金拖欠',
                    solution: '正规挂牌交易、验真地块性质、完善履约保证',
                    cta: '关注我们或评论区领取《土地流转标准化避坑合同模板》',
                    fission_topic: item.title || ''
                };
                const fissionTopic = skeleton.fission_topic || '';
                const badgeColor = outburst.badge_color || '#3b82f6';
                const tag = outburst.tag || '标杆视频';
                const score = outburst.score ? Number(outburst.score).toFixed(1) : '';

                return `
                    <tr style="border-bottom:1px solid rgba(255,255,255,0.05)">
                        <td style="padding:10px 12px; vertical-align:top">
                            <div style="font-weight:600; color:#93c5fd">${escapeExposureHtml(author)}</div>
                            <div style="font-size:10.5px; color:#94a3b8; margin-top:2px">${escapeExposureHtml(category)}</div>
                            <div style="display:inline-block; margin-top:5px; font-size:10px; padding:2px 6px; border-radius:4px; font-weight:600; background:${badgeColor}22; color:${badgeColor}; border:1px solid ${badgeColor}55">
                                ${escapeExposureHtml(tag)} ${score ? `(${score}x)` : ''}
                            </div>
                        </td>
                        <td style="padding:10px 12px; vertical-align:top">
                            <div style="font-weight:600; color:#f8fafc; font-size:12.5px; line-height:1.4">${escapeExposureHtml(title)}</div>
                            ${fissionTopic ? `
                                <div style="margin-top:6px; font-size:11px; padding:4px 8px; border-radius:4px; background:rgba(251,146,60,0.1); border:1px dashed rgba(251,146,60,0.3); color:#fdba74; line-height:1.4">
                                    <strong>💡 建议裂变：</strong>${escapeExposureHtml(fissionTopic)}
                                </div>
                            ` : ''}
                        </td>
                        <td style="padding:10px 12px; vertical-align:top">
                            <div style="display:flex; flex-direction:column; gap:4px; font-size:11px; line-height:1.45; background:rgba(0,0,0,0.25); padding:8px 10px; border-radius:6px; border:1px solid rgba(255,255,255,0.06)">
                                <div><span style="color:#eab308; font-weight:700">🎣 黄金钩子：</span><span style="color:#fef08a">${escapeExposureHtml(skeleton.hook || '')}</span></div>
                                <div><span style="color:#ef4444; font-weight:700">⚠️ 核心痛点：</span><span style="color:#fca5a5">${escapeExposureHtml(skeleton.problem || '')}</span></div>
                                <div><span style="color:#22c55e; font-weight:700">💡 实操解法：</span><span style="color:#86efac">${escapeExposureHtml(skeleton.solution || '')}</span></div>
                                <div><span style="color:#3b82f6; font-weight:700">🎯 留资引导：</span><span style="color:#93c5fd">${escapeExposureHtml(skeleton.cta || '')}</span></div>
                            </div>
                        </td>
                        <td style="padding:10px 12px; text-align:center; vertical-align:top">
                            <div style="display:flex; flex-direction:column; gap:6px; align-items:center">
                                <button class="btn btn-secondary" onclick="pushRadarAssetToAmProduction(${idx})" style="width:100%; padding:5px 8px; font-size:11px; background:rgba(251,146,60,0.15); color:#fb923c; border-color:rgba(251,146,60,0.3)">
                                    🚀 推送AM生产
                                </button>
                                <button class="btn btn-secondary" onclick="copyScriptSkeleton(${idx})" style="width:100%; padding:4px 8px; font-size:11px">
                                    📋 复制4段骨架
                                </button>
                            </div>
                        </td>
                    </tr>
                `;
            }).join('');
        }
    } catch (e) {
        console.error('[Exposure] 获取竞品雷达失败:', e);
        if (badge) {
            badge.className = 'status error';
            badge.textContent = '❌ 雷达数据加载失败: ' + e.message;
        }
    }
}

async function triggerCompetitorRadar() {
    const btn = document.getElementById('btnTriggerRadar');
    const badge = document.getElementById('radarStatusBadge');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ 巡检启动中...';
    }
    try {
        const res = await api('trigger_competitor_radar', { platform: 'douyin', limit: 3 });
        if (res && res.success) {
            if (badge) {
                badge.className = 'status warning';
                badge.textContent = '⏳ 竞品巡检中(免截图)...';
            }
            if (typeof showToast === 'function') {
                showToast(res.message || '🚀 竞品雷达巡检已启动，单次巡检约2-3分钟完成！', 'success');
            }
            setTimeout(loadCompetitorRadar, 5000);
        } else {
            if (typeof showToast === 'function') {
                showToast('❌ 启动失败: ' + (res?.error || '未知错误'), 'error');
            }
        }
    } catch (e) {
        if (typeof showToast === 'function') showToast('❌ 巡检请求异常: ' + e.message, 'error');
    } finally {
        if (btn) {
            setTimeout(() => {
                btn.disabled = false;
                btn.textContent = '🚀 立即执行轻量巡检 (2-3分钟)';
            }, 3000);
        }
    }
}

// 🚀 一键将四段式口播骨架推送到 AM 生产队列
async function pushRadarAssetToAmProduction(idx) {
    const asset = window.cachedRadarAssets && window.cachedRadarAssets[idx];
    if (!asset) {
        if (typeof showToast === 'function') showToast('未找到该资产', 'warning');
        return;
    }
    const skeleton = asset.script_skeleton || {};
    const title = skeleton.fission_topic || asset.title || '竞品爆款口播拆解';
    const payload = {
        title: title,
        hook: skeleton.hook || asset.title || '',
        problem: skeleton.problem || '',
        solution: skeleton.solution || '',
        cta: skeleton.cta || '',
        platform: 'douyin',
        account_id: '1'
    };

    if (typeof showToast === 'function') {
        showToast(`⏳ 正在将骨架「${title}」推入 AM 矩阵生产队列...`, 'info');
    }

    try {
        const res = await api('push_radar_asset_to_am_production', payload);
        if (res && res.success) {
            if (typeof showToast === 'function') {
                showToast(`✅ 成功推入 AM 选题队列！排队序号/路径: ${res.queue_path || '已排产'}`, 'success');
            }
        } else {
            if (typeof showToast === 'function') {
                showToast('❌ 推送失败: ' + (res?.error || '未知错误'), 'error');
            }
        }
    } catch (e) {
        if (typeof showToast === 'function') showToast('❌ 请求异常: ' + e.message, 'error');
    }
}

// 📋 复制四段式口播骨架到剪贴板
function copyScriptSkeleton(idx) {
    const asset = window.cachedRadarAssets && window.cachedRadarAssets[idx];
    if (!asset) return;
    const skeleton = asset.script_skeleton || {};
    const text = `【短视频爆款四段式口播脚本】\n📌 建议主题：${skeleton.fission_topic || asset.title}\n\n🎣 前3秒黄金钩子：\n${skeleton.hook || '无'}\n\n⚠️ 核心痛点矛盾：\n${skeleton.problem || '无'}\n\n💡 核心实操解法：\n${skeleton.solution || '无'}\n\n🎯 留资引导行动：\n${skeleton.cta || '无'}`;

    navigator.clipboard.writeText(text).then(() => {
        if (typeof showToast === 'function') showToast('📋 四段式口播脚本骨架已复制到剪贴板！', 'success');
    }).catch(() => {
        if (typeof showToast === 'function') showToast('⚠️ 剪贴板写入失败，请手动选择复制', 'warning');
    });
}

// 📥 单条客资推入微信私域 CC
async function pushCompetitorLeadToCc(idx) {
    const lead = window.cachedRadarLeads && window.cachedRadarLeads[idx];
    if (!lead) return;
    const btn = document.getElementById(`btnSyncCc_${idx}`);
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ 同步中...';
    }

    try {
        const res = await api('push_competitor_lead_to_cc', lead);
        if (res && res.success) {
            lead.is_synced_to_cc = true;
            if (btn) {
                btn.textContent = '✅ 已推CC';
                btn.style.background = 'rgba(100,116,139,0.2)';
                btn.style.color = '#94a3b8';
                btn.style.borderColor = '#475569';
            }
            if (typeof showToast === 'function') {
                showToast(res.message || `✅ 成功转入微信CC客资库: ${lead.author}`, 'success');
            }
        } else {
            if (btn) btn.disabled = false;
            if (typeof showToast === 'function') showToast('❌ 转入失败: ' + (res?.error || '接口报错'), 'error');
        }
    } catch (e) {
        if (btn) btn.disabled = false;
        if (typeof showToast === 'function') showToast('❌ 同步异常: ' + e.message, 'error');
    }
}

// 💬 复制截流专业回复话术
function copyCompetitorReply(idx) {
    const lead = window.cachedRadarLeads && window.cachedRadarLeads[idx];
    if (!lead) return;
    const author = lead.author || '老板';
    const replyText = `@${author} 您好！我们是四川本地农村产权流转服务中心，您咨询的这片区域我们已实地验真过多处连片果园与大棚地块，均带独立水电路、无权属纠纷。方便的话您可以私信我们留个联系方式，发您详细地块航拍测绘红线与真实租金明细~`;

    navigator.clipboard.writeText(replyText).then(() => {
        if (typeof showToast === 'function') showToast(`💬 已复制针对【${author}】的合规截流回复话术！`, 'success');
    }).catch(() => {
        if (typeof showToast === 'function') showToast('⚠️ 剪贴板写入失败', 'warning');
    });
}

// 📥 批量全量同步截流客资至微信CC
async function batchSyncRadarLeadsToCc() {
    const leads = window.cachedRadarLeads || [];
    if (!leads.length) {
        if (typeof showToast === 'function') showToast('当前暂无可同步客资', 'warning');
        return;
    }
    const unsynced = leads.filter(l => !l.is_synced_to_cc);
    if (!unsynced.length) {
        if (typeof showToast === 'function') showToast('所有客资均已同步至CC客资库', 'info');
        return;
    }

    if (typeof showToast === 'function') {
        showToast(`⏳ 正在批量沉淀 ${unsynced.length} 条客资至微信私域...`, 'info');
    }

    let successCount = 0;
    for (let i = 0; i < leads.length; i++) {
        if (!leads[i].is_synced_to_cc) {
            try {
                const res = await api('push_competitor_lead_to_cc', leads[i]);
                if (res && res.success) {
                    leads[i].is_synced_to_cc = true;
                    successCount++;
                    const btn = document.getElementById(`btnSyncCc_${i}`);
                    if (btn) {
                        btn.textContent = '✅ 已推CC';
                        btn.style.background = 'rgba(100,116,139,0.2)';
                        btn.style.color = '#94a3b8';
                        btn.style.borderColor = '#475569';
                    }
                }
            } catch (e) {
                console.warn('Sync lead error:', e);
            }
        }
    }

    if (typeof showToast === 'function') {
        showToast(`🎉 批量同步完成：${successCount} 条商机已成功沉淀至微信CC！`, 'success');
    }
}

function pushRadarAssetToAm(idx) {
    pushRadarAssetToAmProduction(idx);
}

function refreshVoUnifiedHubAll() {
    checkExposureStatus();
    loadCompetitorRadar();
    if (typeof window.refreshActiveMiningAll === 'function') {
        window.refreshActiveMiningAll();
    }
    if (typeof showToast === 'function') showToast('🔄 已触发全舱数据刷新', 'info');
}

window.loadCompetitorRadar = loadCompetitorRadar;
window.triggerCompetitorRadar = triggerCompetitorRadar;
window.pushRadarAssetToAm = pushRadarAssetToAm;
window.pushRadarAssetToAmProduction = pushRadarAssetToAmProduction;
window.copyScriptSkeleton = copyScriptSkeleton;
window.pushCompetitorLeadToCc = pushCompetitorLeadToCc;
window.copyCompetitorReply = copyCompetitorReply;
window.batchSyncRadarLeadsToCc = batchSyncRadarLeadsToCc;
window.refreshVoUnifiedHubAll = refreshVoUnifiedHubAll;


