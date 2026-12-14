/* Matrix Social Tab Logic v2.0 */

async function startSocial(p, accountId = null) {
    const serialOwnsReply = (p === 'douyin' || p === 'wechat') && window._socialSchedule && window._socialSchedule.serial_running;
    if (serialOwnsReply) {
        const nextAt = window._socialSchedule.next_window_at || '下一回复窗口';
        if (typeof showToast === 'function') {
            showToast('串行总控正在运行，回复按窗口安排。下一窗口 ' + nextAt, 'error');
        }
        checkSocialSchedulerStatus();
        return;
    }
    let btn, status;
    if (accountId) {
        const prefix = p === 'douyin' ? 'Douyin' : 'Wechat';
        btn = document.getElementById(`btnStart${prefix}${accountId}`);
        status = document.getElementById(`social${prefix}Status${accountId}`);
    } else {
        const prefix = p.charAt(0).toUpperCase() + p.slice(1);
        btn = document.getElementById(`btnStart${prefix}`);
        status = document.getElementById(`${p}Status`);
    }
    
    if (btn) btn.disabled = true;
    if (status) {
        status.className = 'status info';
        safeSetHTML(status, '正在启动...');
    }
    
    try {
        const payload = { platform: p };
        if (p === 'douyin') {
            const autoCommentSend = document.getElementById('chkDouyinAutoCommentSend');
            const autoPrivateSend = document.getElementById('chkDouyinAutoPrivateSend');
            payload.auto_comment_send = autoCommentSend ? autoCommentSend.checked : false;
            payload.auto_private_send = autoPrivateSend ? autoPrivateSend.checked : false;
            payload.auto_send = payload.auto_comment_send || payload.auto_private_send;
        } else if (p === 'wechat') {
            const autoCommentSend = document.getElementById('chkWechatAutoCommentSend');
            const autoPrivateSend = document.getElementById('chkWechatAutoPrivateSend');
            payload.auto_comment_send = autoCommentSend ? autoCommentSend.checked : false;
            payload.auto_private_send = autoPrivateSend ? autoPrivateSend.checked : false;
            payload.auto_send = payload.auto_comment_send || payload.auto_private_send;
        }
        if (accountId) {
            payload.account_id = accountId;
        } else {
            const prefix = p.charAt(0).toUpperCase() + p.slice(1);
            const chk = document.getElementById(`chkAttach${prefix}`);
            payload.attach = chk ? chk.checked : false;
        }
        
        const res = await api('start_social', payload);
        if (res.success) {
            if (status) {
                status.className = 'status success';
                safeSetHTML(status, '🟢 运行中...');
            }
            monitorSocialLogs();
            setTimeout(checkSocialSchedulerStatus, 1500);
        } else {
            if (status) {
                status.className = 'status error';
                safeSetHTML(status, '❌ 失败: ' + escapeHtml(res.error));
            }
            if (btn) btn.disabled = false;
        }
    } catch(e) { 
        if (btn) btn.disabled = false; 
    }
}

async function stopSocial(p, accountId = null) {
    let btn, status;
    const prefix = p.charAt(0).toUpperCase() + p.slice(1);
    if (accountId) {
        btn = document.getElementById(`btnStop${prefix}${accountId}`);
        status = document.getElementById(`social${prefix}Status${accountId}`);
    } else {
        btn = document.getElementById(`btnStop${prefix}`);
        status = document.getElementById(`${p}Status`);
    }
    
    if (btn) btn.disabled = true;
    if (status) {
        status.className = 'status info';
        safeSetHTML(status, '正在停止...');
    }
    
    try {
        const res = await api('stop_social', { platform: p, account_id: accountId });
        if (res.success) {
            if (status) {
                status.className = 'status warning';
                safeSetHTML(status, '⏹️ 已停止');
            }
            setTimeout(checkSocialSchedulerStatus, 1500);
            // === 修复：手动停止后自动恢复串行调度 ===
            resumeSerialSchedulerAfterSocialStop();
        } else {
            if (status) {
                status.className = 'status error';
                safeSetHTML(status, '❌ 停止失败: ' + escapeHtml(res.error));
            }
            if (btn) btn.disabled = false;
        }
    } catch(e) { 
        if (btn) btn.disabled = false; 
    }
}

async function peekBrowser(p, accountId = null) { 
    await api('peek_browser', {platform: p, account_id: accountId}); 
}

function updateSocialConsole(el, logs, forceScroll = false) {
    if (!el || !logs || el.dataset.lastLog === logs) return;
    const nearBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 24;
    el.dataset.lastLog = logs;
    el.innerText = logs;
    if (forceScroll || nearBottom) {
        el.scrollTop = el.scrollHeight;
    }
}

async function refreshSocialLogs(forceScroll = false) {
    monitorSocialLogs();
}

function monitorSocialLogs() {
    startLogStream('social_douyin', 'douyinConsole');
    startLogStream('social_wechat', 'socialWechatConsole');
}

async function refreshSocialStatsAndLogs() {
    await Promise.all([
        refreshStats(),
        refreshSocialLogs(true)
    ]);
}

async function refreshStats() {
    try {
        const res = await api('get_reply_stats');
        if (res.success && res.stats) {
            const paintPlatformStats = (prefix, bucket) => {
                const data = bucket || {};
                const sent = data.sent != null ? data.sent : ((data.private_messages || 0) + (data.comments || 0));
                const fields = {
                    Patrol: data.patrol_rounds || 0,
                    Drafts: data.new_drafts || 0,
                    Pending: data.pending_human || 0,
                    Sent: sent,
                };
                Object.entries(fields).forEach(([key, value]) => {
                    const el = document.getElementById(`stat${prefix}${key}`);
                    if (el) el.innerText = value;
                });
            };
            paintPlatformStats('Douyin', res.stats.douyin);
            paintPlatformStats('Wechat', res.stats.wechat);
            const schedule = res.stats.schedule || {};
            window._socialSchedule = schedule;
            const offlineBanner = document.getElementById('socialSerialOfflineBanner');
            const isOfflineAlert = !!schedule.serial_offline_alert;
            if (offlineBanner) {
                offlineBanner.style.display = isOfflineAlert ? 'flex' : 'none';
            }
            const windowEl = document.getElementById('socialNextWindow');
            if (windowEl) {
                if (isOfflineAlert) {
                    windowEl.style.color = '#ef4444';
                    windowEl.innerHTML = '🚨 <b style="color:#ef4444">串行总控离线停摆！</b>当前处于工作时段（07:00-23:30），客户私信与评论自动化已停止，请立即启动自愈！';
                } else {
                    windowEl.style.color = '#86efac';
                    const current = schedule.current_window_text ? `当前窗口 ${schedule.current_window_text}。` : '当前不在回复窗口。';
                    const serial = schedule.serial_running ? '串行总控运行中。' : '串行总控未运行。';
                    const nextAt = schedule.next_window_at || '-';
                    windowEl.textContent = `${current}${serial}下一回复窗口：${schedule.next_window_text || ''} ${nextAt}`;
                }
            }

            // 同步自动发送复选框状态（与后台设置保持一致）
            if (res.stats.settings) {
                const s = res.stats.settings;
                const chkDyComment = document.getElementById('chkDouyinAutoCommentSend');
                const chkDyPrivate = document.getElementById('chkDouyinAutoPrivateSend');
                const chkWxComment = document.getElementById('chkWechatAutoCommentSend');
                const chkWxPrivate = document.getElementById('chkWechatAutoPrivateSend');
                if (chkDyComment && s.douyin) chkDyComment.checked = !!s.douyin.auto_comment_send;
                if (chkDyPrivate && s.douyin) chkDyPrivate.checked = !!s.douyin.auto_private_send;
                if (chkWxComment && s.wechat) chkWxComment.checked = !!s.wechat.auto_comment_send;
                if (chkWxPrivate && s.wechat) chkWxPrivate.checked = !!s.wechat.auto_private_send;
            }
        }
    } catch(e) {
        console.error('刷新统计失败:', e);
    }
}

function safeNick(n) { return String(n || '').replace(/['"\\\n\r]/g, ''); }

// ── 商机跟进记录 ─────────────────────────────
const FOLLOWUP_RESULTS = ['已打电话', '未接通', '已私信回复', '已加微信', '已约看地/面谈', '已报价/发资料', '已成交', '无意向/空号'];
const FOLLOWUP_COLORS = {
    '已打电话': '#60a5fa', '未接通': '#f87171', '已私信回复': '#a78bfa', '已加微信': '#10b981',
    '已约看地/面谈': '#f59e0b', '已报价/发资料': '#fbbf24', '已成交': '#22c55e', '无意向/空号': '#94a3b8',
};
const _leadRows = {};
function leadKey(l) {
    const k = 'L' + Object.keys(_leadRows).length;
    _leadRows[k] = l;
    return k;
}
function _leadRef(l) { return { id: l.id || '-', timestamp: l.time, nickname: safeNick(l.nickname) }; }
function _dateAfter(days) {
    const d = new Date(); d.setDate(d.getDate() + days);
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
}
function _closeLeadPanel() { const el = document.getElementById('leadFollowupPanel'); if (el) el.remove(); }
function _leadPanel(title, bodyHtml) {
    _closeLeadPanel();
    const wrap = document.createElement('div');
    wrap.id = 'leadFollowupPanel';
    wrap.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.55);z-index:10050;display:flex;align-items:center;justify-content:center;padding:16px;';
    wrap.addEventListener('click', e => { if (e.target === wrap) _closeLeadPanel(); });
    const box = document.createElement('div');
    box.style.cssText = 'background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:12px;width:100%;max-width:440px;max-height:85vh;overflow:auto;padding:18px 20px;box-shadow:0 10px 40px rgba(0,0,0,0.5);font-size:13px;';
    box.innerHTML = '<div style="font-size:15px;font-weight:700;margin-bottom:12px">' + title + '</div>' + bodyHtml;
    wrap.appendChild(box);
    document.body.appendChild(wrap);
    return box;
}

window.openLeadFollowup = function(key) {
    const l = _leadRows[key];
    if (!l) return;
    const opts = FOLLOWUP_RESULTS.map(r =>
        '<label style="display:inline-flex;align-items:center;gap:4px;margin:0 10px 8px 0;cursor:pointer">'
        + '<input type="radio" name="lfResult" value="' + r + '">' + r + '</label>').join('');
    const quick = [[1, '明天'], [3, '3天后'], [7, '一周后']].map(([d, t]) =>
        '<a href="javascript:void(0)" data-days="' + d + '" style="color:#60a5fa;margin-left:8px;font-size:12px">' + t + '</a>').join('');
    const box = _leadPanel('跟进：' + escapeHtml(l.nickname || ''),
        '<div style="color:#94a3b8;margin-bottom:10px">' + escapeHtml((l.phone && l.phone !== '-') ? '电话 ' + l.phone : (l.wechat !== '-' ? '微信 ' + l.wechat : '')) + '</div>'
        + '<div style="margin-bottom:6px;color:#94a3b8">这次跟进的结果（可不选）</div><div>' + opts + '</div>'
        + '<div style="margin:8px 0 6px;color:#94a3b8">备注（可不填）</div>'
        + '<textarea id="lfNote" rows="3" maxlength="300" placeholder="如：要 50 亩以上，预算 800/亩" style="width:100%;box-sizing:border-box;background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:6px;padding:6px"></textarea>'
        + '<div id="lfNextRow" style="margin:10px 0 6px;color:#94a3b8">下次跟进日期（可不填）' + quick + '</div>'
        + '<input id="lfNext" type="date" style="background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:6px;padding:4px 6px">'
        + '<div style="display:flex;justify-content:flex-end;gap:10px;margin-top:16px">'
        + '<button class="btn btn-secondary" id="lfCancel" style="padding:4px 14px">取消</button>'
        + '<button class="btn btn-primary" id="lfSave" style="padding:4px 14px">保存</button></div>');
    const nextInput = box.querySelector('#lfNext');
    box.querySelectorAll('#lfNextRow a').forEach(a => a.addEventListener('click', () => { nextInput.value = _dateAfter(+a.dataset.days); }));
    const syncNextState = (val) => {
        const closed = ['已成交', '无意向/空号'].includes(val);
        nextInput.disabled = closed;
        if (closed) nextInput.value = '';
        if (val === '未接通' && !nextInput.value) nextInput.value = _dateAfter(1);
    };
    box.querySelectorAll('input[name="lfResult"]').forEach(r => {
        // 允许再次点击已选项取消选择，从而直接仅保存备注
        (r.parentElement || r).addEventListener('mousedown', () => { r.dataset.wasChecked = r.checked ? '1' : ''; });
        r.addEventListener('click', () => {
            if (r.dataset.wasChecked === '1') {
                r.checked = false;
                r.dataset.wasChecked = '';
                syncNextState('');
            }
        });
        r.addEventListener('change', () => syncNextState(r.checked ? r.value : ''));
    });
    box.querySelector('#lfCancel').addEventListener('click', _closeLeadPanel);
    box.querySelector('#lfSave').addEventListener('click', async () => {
        const result = (box.querySelector('input[name="lfResult"]:checked') || {}).value || '';
        const note = box.querySelector('#lfNote').value.trim();
        const nextDate = nextInput.value;
        if (!result && !note && !nextDate) {
            showToast('请至少选择跟进结果或填写备注', 'warning');
            return;
        }
        const res = await api('add_lead_followup', Object.assign(_leadRef(l), {
            result: result, note: note, next_date: nextDate,
        }));
        if (res.success) {
            _closeLeadPanel();
            showToast('已记录' + (result ? '：' + result : '备注') + (res.promoted ? '（已转入账本）' : ''), 'success');
            refreshLeads();
        } else {
            showToast('保存失败：' + (res.error || ''), 'error');
        }
    });
};

window.showLeadFollowupLog = function(key) {
    const l = _leadRows[key];
    if (!l) return;
    const items = (l.followups || []).slice().reverse().map(x =>
        '<div style="border-left:3px solid ' + (FOLLOWUP_COLORS[x.result] || '#64748b') + ';padding:4px 0 4px 10px;margin-bottom:8px">'
        + '<div><b>' + escapeHtml(x.result || '仅备注') + '</b> <span style="color:#94a3b8;font-size:12px">' + escapeHtml(x.at || '') + '</span></div>'
        + (x.note ? '<div style="color:#cbd5e1">' + escapeHtml(x.note) + '</div>' : '')
        + (x.next_date ? '<div style="color:#94a3b8;font-size:12px">下次跟进 ' + escapeHtml(x.next_date) + '</div>' : '')
        + '</div>').join('') || '<div style="color:#94a3b8">暂无记录</div>';
    const box = _leadPanel('跟进记录：' + escapeHtml(l.nickname || ''), items
        + '<div style="text-align:right;margin-top:10px"><button class="btn btn-secondary" id="lfClose" style="padding:4px 14px">关闭</button></div>');
    box.querySelector('#lfClose').addEventListener('click', _closeLeadPanel);
};

window.undoLeadFollowup = async function(key) {
    const l = _leadRows[key];
    if (!l) return;
    const lastLog = (l.followups || []).slice(-1)[0];
    const lastLabel = (lastLog && (lastLog.result || '仅备注')) || l.followup_status || '备注';
    if (!(await confirm('撤销最近一次跟进「' + lastLabel + '」？'))) return;
    const res = await api('undo_lead_followup', _leadRef(l));
    if (res.success) { showToast('已撤销', 'success'); refreshLeads(); }
    else showToast('撤销失败：' + (res.error || ''), 'error');
};

window.showLeadConversation = function(key) {
    const l = _leadRows[key];
    if (!l) return;
    const conv = l.conversation || [];
    const items = conv.map(x => '<div style="padding:6px 0;border-bottom:1px solid #1e293b">'
        + '<div style="font-size:11px;color:#94a3b8">' + escapeHtml(x.at || '') + (x.video ? ' · 视频《' + escapeHtml(x.video) + '》' : '') + '</div>'
        + '<div><b style="color:' + (x.who === '我方' ? '#60a5fa' : '#fbbf24') + '">' + escapeHtml(x.who) + '：</b>' + escapeHtml(x.text) + '</div>'
        + '</div>').join('') || '<div style="color:#94a3b8">暂无沟通记录</div>';
    const box = _leadPanel('沟通记录：' + escapeHtml(l.nickname || '') + '（' + conv.length + ' 条）', items
        + '<div style="text-align:right;margin-top:10px"><button class="btn btn-secondary" id="lcClose" style="padding:4px 14px">关闭</button></div>');
    box.querySelector('#lcClose').addEventListener('click', _closeLeadPanel);
};

function renderLeadContext(l, key) {
    const line = (label, html) => '<div style="margin-bottom:3px"><span style="color:#94a3b8">' + label + '：</span>' + html + '</div>';
    const parts = [];
    if (l.source_detail) parts.push(line('来源', escapeHtml(l.source_detail)));
    const videos = l.source_videos || [];
    if (videos.length) parts.push(line('关注视频', videos.map(v => '《' + escapeHtml(v) + '》').join('<br>')));
    const typeColor = l.customer_type === '需求方' ? '#34d399' : (l.customer_type === '资源方' ? '#a78bfa' : '#94a3b8');
    const tags = (l.intent_tags || []).map(t => '<span style="color:#94a3b8;font-size:11px"> #' + escapeHtml(t) + '</span>').join('');
    const need = l.need_summary && l.need_summary !== '-' ? escapeHtml(l.need_summary) : '<span style="color:#64748b">未说明</span>';
    parts.push(line('需求', '<span style="color:' + typeColor + ';font-weight:600">[' + escapeHtml(l.customer_type || '待判断') + ']</span> ' + need + tags));
    const res = l.resources || [];
    parts.push(line('关注资源', res.length
        ? res.map(r => '<span style="color:#fbbf24">' + escapeHtml(r.id) + '</span>' + (r.video && !videos.length ? ' 《' + escapeHtml(r.video) + '》' : '')).join('、')
        : '<span style="color:#64748b">未匹配到具体资源</span>'));
    const conv = l.conversation || [];
    if (conv.length) {
        const recent = conv.slice(-3).map(x => '<div style="color:#cbd5e1;font-size:11.5px"><span style="color:#64748b">' + escapeHtml((x.at || '').slice(5)) + '</span> '
            + '<b style="color:' + (x.who === '我方' ? '#60a5fa' : '#fbbf24') + '">' + escapeHtml(x.who) + '</b>：' + escapeHtml(x.text) + '</div>').join('');
        parts.push('<div style="margin-top:4px;padding-top:4px;border-top:1px dashed #334155"><span style="color:#94a3b8">沟通摘要（共 ' + conv.length + ' 条）：</span>'
            + (conv.length > 3 ? ' <a href="javascript:void(0)" onclick="showLeadConversation(\'' + key + '\')" style="color:#60a5fa;font-size:11px;text-decoration:underline">查看全部</a>' : '')
            + recent + '</div>');
    } else {
        parts.push(line('客户原话', escapeHtml(compactText(l.customer_message || l.message))));
    }
    return parts.join('');
}

var _cachedAllLeads = [];

function _getLeadSortTs(l) {
    if (typeof l.sort_ts === 'number' && l.sort_ts > 0) return l.sort_ts;
    const norm = String(l.time || '').trim().replace('T', ' ');
    const ms = Date.parse(norm.replace(' ', 'T'));
    return Number.isFinite(ms) ? ms / 1000 : 0;
}

function _getLeadTodoBucket(l) {
    // 3: 今天到期该跟进；2: 尚未跟进（含未跟进正式商机与待入账本候选）；1: 跟进中/已加微信；0: 已成交/无意向已结案
    if (l.followup_due) return 3;
    const isAdded = !!l.wechat_added;
    const fStatus = l.followup_status || (isAdded ? '已加微信' : '');
    if (['已成交', '无意向/空号'].includes(fStatus)) return 0;
    const hasLogs = (l.followups || []).length > 0;
    if (l.followup || (!fStatus && !hasLogs && !l.followup_note && !l.next_followup_date)) return 2;
    return 1;
}

function getLeadsSortMode() {
    const sel = document.getElementById('leadsSortMode');
    let saved = 'time_desc';
    try {
        saved = localStorage.getItem('agri_leads_sort_mode') || 'time_desc';
    } catch (e) {}
    if (!['time_desc', 'todo_first', 'time_asc'].includes(saved)) saved = 'time_desc';
    if (sel && sel.value !== saved) sel.value = saved;
    return sel ? sel.value : saved;
}

window.onLeadsSortModeChange = function(mode) {
    if (!['time_desc', 'todo_first', 'time_asc'].includes(mode)) mode = 'time_desc';
    try { localStorage.setItem('agri_leads_sort_mode', mode); } catch (e) {}
    const sel = document.getElementById('leadsSortMode');
    if (sel) sel.value = mode;
    renderLeadsRows();
};

window.toggleLeadsTimeSort = function() {
    const cur = getLeadsSortMode();
    window.onLeadsSortModeChange(cur === 'time_desc' ? 'time_asc' : 'time_desc');
};

function renderLeadsRows() {
    var tbody = document.getElementById('leadsTableBody');
    if (!tbody) return;
    const rows = _cachedAllLeads || [];
    Object.keys(_leadRows).forEach(k => delete _leadRows[k]);
    const summaryEl = document.getElementById('leadsLedgerSummary');
    const openRows = rows.filter(l => !l.archived).slice();
    const archivedRows = rows.filter(l => l.archived);

    const sortMode = getLeadsSortMode();
    const arrowEl = document.getElementById('leadsTimeSortArrow');
    if (arrowEl) {
        arrowEl.textContent = sortMode === 'time_asc' ? '▴' : '▾';
        arrowEl.style.color = sortMode === 'todo_first' ? '#94a3b8' : '#38bdf8';
    }

    openRows.sort((a, b) => {
        const ta = _getLeadSortTs(a);
        const tb = _getLeadSortTs(b);
        if (sortMode === 'time_asc') return ta - tb;
        if (sortMode === 'todo_first') {
            const ba = _getLeadTodoBucket(a);
            const bb = _getLeadTodoBucket(b);
            if (bb !== ba) return bb - ba;
            return tb - ta;
        }
        return tb - ta;
    });

    if (summaryEl) {
        const followups = openRows.filter(l => l.followup).length;
        const due = openRows.filter(l => l.followup_due).length;
        summaryEl.textContent = (due ? `今天该跟进 ${due} · ` : '') + `待处理 ${openRows.length - followups}` + (followups ? ` · 待跟进 ${followups}` : '') + (archivedRows.length ? ` · 已结束满3天已隐藏 ${archivedRows.length}` : '');
    }
    if (!openRows.length && !archivedRows.length) {
        safeSetHTML(tbody, '<tr><td colspan="6" style="padding:20px; text-align:center;">暂无商机</td></tr>');
        return;
    }
    const renderLeadRow = (l) => {
        const contactParts = []
        if (l.phone && l.phone !== '-') {
            const phones = l.phone.split(', ')
            const phoneSpans = phones.map(p => '<span style="cursor:pointer; text-decoration:underline; color:#fbbf24" onclick="copyToClipboard(\'' + escapeHtml(p) + '\')" title="点击复制">' + escapeHtml(p) + '</span>').join(', ')
            contactParts.push('电话: ' + phoneSpans)
        }
        if (l.wechat && l.wechat !== '-') {
            const wechats = l.wechat.split(', ')
            const wechatSpans = wechats.map(w => '<span style="cursor:pointer; text-decoration:underline; color:#60a5fa" onclick="copyToClipboard(\'' + escapeHtml(w) + '\')" title="点击复制">' + escapeHtml(w) + '</span>').join(', ')
            contactParts.push('微信: ' + wechatSpans)
        }
        const contact = contactParts.join('<br>') || '-'

        const isAdded = !!l.wechat_added
        const hasLogs = (l.followups || []).length > 0
        const fStatus = l.followup_status || (isAdded ? '已加微信' : '')
        const isDone = ['已成交', '无意向/空号'].includes(fStatus)
        const trStyle = isDone ? 'style="opacity:0.5; background:rgba(0,0,0,0.15);"'
            : (l.followup_due ? 'style="background:rgba(251,191,36,0.10);"' : '')

        const key = leadKey(l)
        const btn = '<button class="btn btn-secondary" onclick="openLeadFollowup(\'' + key + '\')" style="padding:2px 10px; font-size:11px; background:rgba(16,185,129,0.15); color:#10b981; border:1px solid rgba(16,185,129,0.3);">跟进</button>'
        let actionHtml = ''
        if (l.followup) {
            actionHtml = '<span style="color:#fbbf24; font-weight:600;">📌 待跟进</span><br><span style="color:#94a3b8;font-size:11px">未入账本，尚未发送</span><br>' + btn
        } else if (fStatus || hasLogs || l.followup_note || l.next_followup_date) {
            const color = fStatus ? (FOLLOWUP_COLORS[fStatus] || '#10b981') : '#94a3b8'
            actionHtml = '<span style="color:' + color + '; font-weight:600;">' + escapeHtml(fStatus || '已备注') + '</span>'
            if (l.followup_at) actionHtml += '<br><span style="color:#94a3b8;font-size:11px">' + escapeHtml(String(l.followup_at).slice(5, 16)) + '</span>'
            if (l.followup_note) actionHtml += '<br><span style="color:#cbd5e1;font-size:11px;white-space:normal;display:inline-block;max-width:180px">' + escapeHtml(l.followup_note) + '</span>'
            if (l.next_followup_date) {
                actionHtml += '<br><span style="color:' + (l.followup_due ? '#f59e0b;font-weight:700' : '#94a3b8') + ';font-size:11px">'
                    + (l.followup_due ? '⏰ 今天该跟进' : '下次 ' + escapeHtml(l.next_followup_date.slice(5))) + '</span>'
            }
            actionHtml += '<br>' + btn
            if (hasLogs) {
                actionHtml += ' <a href="javascript:void(0)" onclick="showLeadFollowupLog(\'' + key + '\')" style="color:#60a5fa;font-size:11px;text-decoration:underline">记录(' + l.followups.length + ')</a>'
                    + ' <a href="javascript:void(0)" onclick="undoLeadFollowup(\'' + key + '\')" style="color:#f87171;font-size:11px;text-decoration:underline">撤销</a>'
            } else if (isAdded) {
                actionHtml += ' <a href="javascript:void(0)" onclick="markWechatAdded(\'' + escapeHtml(l.time) + '\', false, \'' + escapeHtml(l.id || '-') + '\', \'' + escapeHtml(safeNick(l.nickname)) + '\')" style="color:#f87171; text-decoration:underline; font-size:11px;">撤销</a>'
            }
        } else {
            actionHtml = '<span style="color:#94a3b8;font-size:11px">未跟进</span><br>' + btn
        }

        const displayTime = String(l.time || '-').replace('T', ' ');
        return '<tr ' + trStyle + '>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(displayTime) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(l.platform) + '<br><span style="color:#94a3b8">' + escapeHtml(l.source_type || '-') + ' / 账号' + escapeHtml(l.account || '-') + '</span></td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(l.nickname) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap;color:#fbbf24">' + contact + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:340px;max-width:560px;white-space:normal;line-height:1.55">' + renderLeadContext(l, key) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center;white-space:nowrap;">' + actionHtml + '</td>'
            + '</tr>'
    };
    const openHtml = openRows.map(renderLeadRow).join('');
    // 已加微信满 3 天的不再显示（导出 Excel 里仍保留）
    safeSetHTML(tbody, openHtml || '<tr><td colspan="6" style="padding:16px;text-align:center;color:#94a3b8">没有待处理商机</td></tr>');
}

async function refreshLeads() {
    var res = await api('get_leads');
    if (res.success) {
        _cachedAllLeads = res.leads || [];
        renderLeadsRows();
    }
}

// 一键复制电话或微信号
window.copyToClipboard = function(text) {
    if (!text || text === '-') return;
    copyText(text);
};

// 标记微信添加状态
window.markWechatAdded = async function(timestamp, status, id, nickname) {
    try {
        const res = await api('mark_wechat_added', { timestamp: timestamp, wechat_added: status, id: id, nickname: nickname });
        if (res.success) {
            if (typeof showToast === 'function') {
                showToast(status ? '商机已标记为“已加微信”' : '已撤销“已加微信”标记', 'success');
            }
            refreshLeads();
        } else {
            showToast('操作失败: ' + res.error, 'error');
        }
    } catch(e) {
        console.error('更新微信添加状态出错:', e);
    }
};

function guardStatusLabel(status) {
    if (status === 'running') return '<span style="color:#60a5fa;font-weight:700">巡检中</span>';
    if (status === 'suspended') return '<span style="color:#f87171;font-weight:700">暂停</span>';
    if (status === 'warning' || status === 'blocked' || status === 'observe') return '<span style="color:#fbbf24;font-weight:700">观察</span>';
    if (status === 'healthy') return '<span style="color:#86efac;font-weight:700">健康</span>';
    return '<span style="color:#fbbf24;font-weight:700">' + escapeHtml(status || '未知') + '</span>';
}

async function refreshReplyGuardHealth() {
    const res = await api('get_reply_guard_health');
    const tbody = document.getElementById('replyGuardHealthTableBody');
    const eventsBox = document.getElementById('replyGuardEvents');
    if (!tbody || !eventsBox) return;
    if (!res.success || !res.health) {
        safeSetHTML(tbody, '<tr><td colspan="7" style="padding:20px; text-align:center;">防封控状态读取失败</td></tr>');
        safeSetHTML(eventsBox, '<div style="color:#94a3b8">暂无事件</div>');
        return;
    }
    safeSetHTML(tbody, (res.health.accounts || []).map(a => {
        const suspendedUntil = a.status === 'suspended' ? (a.suspended_until || '-') : '-'
        return '<tr>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center;white-space:normal;min-width:150px">' + escapeHtml(a.display_account || ((a.platform || '') + a.account)) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center">' + guardStatusLabel(a.status) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center">' + escapeHtml(a.hour_sent) + ' / ' + escapeHtml(a.hourly_limit) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center">' + escapeHtml(a.day_sent) + ' / ' + escapeHtml(a.daily_limit) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center">' + escapeHtml(a.consecutive_failures) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(suspendedUntil) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;max-width:240px">' + escapeHtml(a.last_error || '-') + (a.last_error && a.last_error !== '-' && a.last_error_at ? '<br><span style="color:#94a3b8">' + escapeHtml(String(a.last_error_at).slice(0, 19)) + '</span>' : '') + '</td>'
            + '</tr>'
    }).join(''));
    const analysis = res.health.analysis || {};
    const eventTitle = analysis.stale ? '历史风控事件' : '最近风控事件';
    const latestEventHtml = (res.health.events || []).length
        ? '<div style="color:#93c5fd;font-weight:700;margin-bottom:4px">' + eventTitle + '</div>'
            + res.health.events.map(e => '<div><span style="color:#94a3b8">' + escapeHtml(e.timestamp) + '</span> 账号' + escapeHtml(e.account) + ' · ' + escapeHtml(e.level) + '<br><span style="color:#cbd5e0">' + escapeHtml(e.reason) + '</span></div>').join('')
        : '<div style="color:#94a3b8">暂无事件</div>';
    const analysisHtml = '<div style="margin-top:8px;border-top:1px solid #334155;padding-top:8px;line-height:1.55">'
        + '<div style="color:#93c5fd;font-weight:700">原因分析 / 自主优化</div>'
        + '<div style="color:#cbd5e0">' + escapeHtml(analysis.summary || '-') + '</div>'
        + '<div style="color:#94a3b8">原因: ' + escapeHtml(analysis.root_cause || '-') + '</div>'
        + '<div style="color:#86efac">优化: ' + escapeHtml(analysis.optimization || '-') + '</div>'
        + '</div>';
    safeSetHTML(eventsBox, latestEventHtml + analysisHtml);
}

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    }[ch]));
}

function compactText(value, fallback = '-') {
    return String(value ?? '').replace(/\s+/g, ' ').trim() || fallback;
}

function percentValue(item) {
    const progress = item.collection_progress || {};
    const raw = progress.completion_percent ?? item.collection_completion_percent ?? 0;
    const num = Number(raw);
    return Number.isFinite(num) ? Math.max(0, Math.min(100, Math.round(num))) : 0;
}

function goalDetails(item, complianceText) {
    const collected = item.collected_fields || (item.collection_progress && item.collection_progress.collected_fields) || [];
    return [
        item.reply_goal ? '目标: ' + item.reply_goal : '',
        item.strategy_stage ? '策略: ' + item.strategy_stage : '',
        collected.length ? '已采: ' + collected.join('、') : '',
        (item.priority_fields || []).length ? '优先问: ' + (item.priority_fields || []).join('、') : '',
        item.professional_angle ? '判断: ' + item.professional_angle : '',
        (item.missing_fields || []).length ? '待补: ' + (item.missing_fields || []).join('、') : '',
        item.collection_guide ? '字段: ' + item.collection_guide : '',
        complianceText,
        item.next_action || ''
    ].filter(Boolean).map(escapeHtml).join('<br>');
}

async function refreshReplyCandidates() {
    const res = await api('get_reply_candidates');
    const tbody = document.getElementById('replyCandidatesTableBody');
    if (!tbody) return;
    if (!res.success || !(res.candidates || []).length) {
        safeSetHTML(tbody, '<tr><td colspan="7" style="padding:20px; text-align:center;">暂无回复草稿</td></tr>');
        return;
    }
    safeSetHTML(tbody, res.candidates.map(c => {
        const compliance = c.compliance_passed === false ? '合规待审' : '合规通过'
        const status = c.sent ? '已发送' : (c.auto_send ? '待确认' : '仅草稿')
        return '<tr>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(c.time) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center">' + escapeHtml(c.account) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(c.source_type) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(c.nickname) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;max-width:260px">' + escapeHtml(c.message) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;max-width:280px;color:#86efac">' + escapeHtml(c.draft_reply) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + status + '<br><span style="color:#94a3b8">' + escapeHtml(compliance) + '</span></td>'
            + '</tr>'
    }).join(''));
}

function priorityLabel(value) {
    if (value >= 3) return '<span style="color:#f87171;font-weight:700">高</span>';
    if (value === 2) return '<span style="color:#fbbf24;font-weight:700">中</span>';
    return '<span style="color:#94a3b8">低</span>';
}

function safeRowId(index) {
    return 'replyFeedback_' + index;
}

function isPrivateLikeSource(sourceType) {
    return /私信|打招呼/.test(String(sourceType || ''));
}

function renderRecentMessages(item) {
    const messages = (item.recent_messages || []).slice(-3);
    const color = isPrivateLikeSource(item.source_type) ? '#86efac' : '#cbd5e0';
    return (messages.length ? messages : [item.message || item.customer_message || '-']).map((msg, idx) => {
        return '<div style="margin-bottom:5px;color:' + color + '"><span style="color:#64748b">#' + (idx + 1) + '</span> ' + escapeHtml(compactText(msg)) + '</div>';
    }).join('');
}

function renderQueueGoalCell(item, complianceText) {
    if (isPrivateLikeSource(item.source_type)) {
        const completion = percentValue(item);
        const goalText = goalDetails(item, complianceText);
        return '<div style="display:flex;align-items:center;gap:8px"><div style="flex:1;height:6px;background:#1f2937;border-radius:99px;overflow:hidden"><div style="height:100%;width:' + completion + '%;background:#22c55e"></div></div><b style="color:#86efac">' + completion + '%</b></div>'
            + '<details style="margin-top:6px"><summary style="cursor:pointer;color:#93c5fd">查看采集目标</summary><div style="margin-top:6px;line-height:1.55;color:#cbd5e0">' + goalText + '</div></details>';
    }
    return '<div style="line-height:1.55;color:#cbd5e0">' + escapeHtml(compactText(item.message || item.customer_message)) + '</div>'
        + '<div style="margin-top:6px;color:#94a3b8">依据: ' + escapeHtml(compactText(item.draft_basis || item.strategy_reason)) + '</div>';
}

function replyStatusBadge(item) {
    if ((item.reply_status || '') === '已回复') {
        const timeText = item.replied_at ? '<br><span style="font-size:11px;color:#94a3b8">' + escapeHtml(String(item.replied_at).slice(11, 19)) + '</span>' : '';
        return '<span style="display:inline-block;color:#86efac;border:1px solid rgba(134,239,172,.45);border-radius:999px;padding:2px 8px;font-weight:700">已回复</span>' + timeText;
    }
    if (String(item.reply_status || '').startsWith('待收尾')) {
        const subText = item.private_domain_status ? '<br><span style="font-size:11px;color:#38bdf8">' + escapeHtml(item.private_domain_status) + '</span>' : '';
        return '<span style="display:inline-block;color:#38bdf8;border:1px solid rgba(56,189,248,.45);border-radius:999px;padding:2px 8px;font-weight:700">待收尾</span>' + subText;
    }
    return '<span style="display:inline-block;color:#fbbf24;border:1px solid rgba(251,191,36,.45);border-radius:999px;padding:2px 8px;font-weight:700">待回复</span>';
}

function replyItemFilterKey(item) {
    return [item.platform || '抖音', item.account || '-', item.account_name || ''].join('|');
}

function isReplyQueueEditing() {
    const active = document.activeElement;
    const tbody = document.getElementById('replyWorkQueueTableBody');
    if (!tbody) return false;
    if (active && tbody.contains(active) && (active.tagName === 'TEXTAREA' || active.tagName === 'INPUT')) {
        return true;
    }
    return Array.from(tbody.querySelectorAll('textarea[data-feedback-key]')).some(el => (el.value || '').trim());
}

function captureReplyFeedbackInputs() {
    window.replyFeedbackDrafts = window.replyFeedbackDrafts || {};
    (window.replyWorkQueueItems || []).forEach((item, index) => {
        const key = item.candidate_key || replyItemFilterKey(item) + '|' + index;
        const rowId = safeRowId(index);
        const replyEl = document.getElementById(rowId + '_reply');
        const basisEl = document.getElementById(rowId + '_basis');
        if (replyEl || basisEl) {
            window.replyFeedbackDrafts[key] = {
                human_reply: replyEl ? replyEl.value : '',
                human_basis: basisEl ? basisEl.value : ''
            };
        }
    });
}

function updateReplyQueueAccountFilter(items) {
    const platformEl = document.getElementById('replyQueuePlatformFilter');
    const accountEl = document.getElementById('replyQueueAccountFilter');
    if (!accountEl) return;
    const platform = platformEl ? platformEl.value : '';
    const current = accountEl.value;
    const accounts = [];
    (items || []).forEach(item => {
        if (platform && item.platform !== platform) return;
        const value = replyItemFilterKey(item);
        if (!accounts.some(acc => acc.value === value)) {
            accounts.push({
                value,
                label: (item.account || '-') + '（' + (item.account_name || '-') + '）'
            });
        }
    });
    accounts.sort((a, b) => a.label.localeCompare(b.label, 'zh-CN'));
    safeSetHTML(accountEl, '<option value="">全部账号</option>' + accounts.map(acc => (
        '<option value="' + escapeHtml(acc.value) + '">' + escapeHtml(acc.label) + '</option>'
    )).join(''));
    if (accounts.some(acc => acc.value === current)) {
        accountEl.value = current;
    }
}

function filteredReplyQueueItems(items) {
    const platformEl = document.getElementById('replyQueuePlatformFilter');
    const accountEl = document.getElementById('replyQueueAccountFilter');
    const platform = platformEl ? platformEl.value : '';
    const account = accountEl ? accountEl.value : '';
    return (items || []).filter(item => {
        if (platform && item.platform !== platform) return false;
        if (account && replyItemFilterKey(item) !== account) return false;
        return true;
    });
}

function isHardBlockedReply(item) {
    const issues = item && item.compliance_issues || [];
    if (issues.some(issue => String(issue).includes('硬拦截'))) return true;
    const customerType = String((item && item.customer_type) || '');
    if (item && item.should_reply === false && customerType.includes('广告')) return true;
    if (item && item.compliance_passed === false && customerType.includes('广告')) return true;
    return false;
}

function renderReplyWorkQueue(items) {
    const tbody = document.getElementById('replyWorkQueueTableBody');
    if (!tbody) return;
    captureReplyFeedbackInputs();
    const filtered = filteredReplyQueueItems(items || []);
    window.replyWorkQueueItems = filtered;
    const summaryEl = document.getElementById('replyQueueFilterSummary');
    if (summaryEl) summaryEl.textContent = '显示 ' + filtered.length + ' / ' + (items || []).length + ' 条';
    if (!filtered.length) {
        safeSetHTML(tbody, '<tr><td colspan="12" style="padding:20px; text-align:center;">当前筛选下暂无待处理回复</td></tr>');
        return;
    }
    window.replyFeedbackDrafts = window.replyFeedbackDrafts || {};
    safeSetHTML(tbody, filtered.map((item, index) => {
        const feedbackKey = item.candidate_key || replyItemFilterKey(item) + '|' + index
        const savedFeedback = window.replyFeedbackDrafts[feedbackKey] || {}
        const savedReply = savedFeedback.human_reply || ''
        const savedBasis = savedFeedback.human_basis || ''
        const typeText = [item.notification_category || '', item.reply_category || '一般互动', item.customer_type || '待判断', item.intent_level ? item.intent_level + '意向' : ''].filter(Boolean).join(' / ')
        const complianceText = item.compliance_passed === false
            ? '合规问题: ' + (item.compliance_issues || []).join('、')
            : '合规通过'
        const lock = item.object_lock || {}
        const lockText = lock.identity_key
            ? (lock.passed === false ? '对象锁定失败' : '对象已锁定')
            : ''
        const contextHint = item.context_source
            ? '<br><span style="color:#94a3b8">上下文: ' + escapeHtml(item.context_source) + '</span>'
            : ''
        const lockHint = lockText
            ? '<br><span style="color:' + (lock.passed === false ? '#f87171' : '#86efac') + '">' + escapeHtml(lockText) + '</span>'
            : ''
        const learningConfidence = Number(item.learning_confidence || 0)
        const learningHint = learningConfidence > 0
            ? '<br><span style="color:#93c5fd">学习优化 ' + Math.round(learningConfidence * 100) + '%：' + escapeHtml(item.learning_rule || '相似案例') + '</span>'
                + (item.learning_basis ? '<br><span style="color:#94a3b8">依据：' + escapeHtml(compactText(item.learning_basis, 90)) + '</span>' : '')
                + (item.ai_draft_before_learning ? '<br><details><summary style="cursor:pointer;color:#94a3b8">查看优化前草稿</summary><div style="margin-top:4px;color:#94a3b8">' + escapeHtml(compactText(item.ai_draft_before_learning)) + '</div></details>' : '')
            : ''
        const sourceColor = isPrivateLikeSource(item.source_type) ? '#86efac' : '#94a3b8'
        const platformColor = item.platform === '视频号' ? '#60a5fa' : (item.platform === '微信' ? '#10b981' : '#f59e0b')
        const rowId = safeRowId(index)
        const hardBlocked = isHardBlockedReply(item)
        const timeParts = String(item.time || '').split(/[T\s]/)
        const dateStr = timeParts[0] || ''
        const timeStr = timeParts[1] || ''
        const timeHtml = dateStr + '<br><span style="color:#94a3b8; font-size:11px;">' + timeStr + '</span>'
        const notifCategory = item.notification_category ? '<br><span style="color:#60a5fa; font-size:11px; font-weight:600;">' + escapeHtml(item.notification_category) + '</span>' : ''
        return '<tr>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center;color:#e2e8f0;font-weight:700">' + (index + 1) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:130px;white-space:normal;line-height:1.45"><b style="color:' + platformColor + '">' + escapeHtml(item.platform || '抖音') + '</b><br><span style="color:#cbd5e0">' + escapeHtml(item.account || '-') + '（' + escapeHtml(item.account_name || '-') + '）</span></td>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center;white-space:nowrap;">' + timeHtml + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:155px;max-width:180px;white-space:normal;word-break:break-all;">' + escapeHtml(item.nickname) + '<br><span style="color:' + sourceColor + '; font-size:11px;">' + escapeHtml(item.source_type) + '</span>' + notifCategory + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center;white-space:nowrap">' + replyStatusBadge(item) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:240px;max-width:360px;white-space:normal;line-height:1.55">' + renderRecentMessages(item) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(typeText) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:190px">' + renderQueueGoalCell(item, complianceText) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:220px;max-width:340px;color:#86efac;white-space:normal;line-height:1.55">' + escapeHtml(compactText(item.draft_reply)) + learningHint + contextHint + lockHint + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:210px"><textarea id="' + rowId + '_reply" data-feedback-key="' + escapeHtml(feedbackKey) + '" placeholder="填入你实际想回复的内容" autocomplete="off" spellcheck="false" style="width:100%;min-height:76px;background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:6px;padding:6px;resize:vertical;position:relative;z-index:2;">' + escapeHtml(savedReply) + '</textarea></td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:210px"><textarea id="' + rowId + '_basis" data-feedback-key="' + escapeHtml(feedbackKey) + '" placeholder="填入回复依据和理由" autocomplete="off" spellcheck="false" style="width:100%;min-height:76px;background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:6px;padding:6px;resize:vertical;position:relative;z-index:2;">' + escapeHtml(savedBasis) + '</textarea></td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:110px;text-align:center">'
            + '<div style="display:flex; flex-direction:column; gap:6px; align-items:center;">'
            + (hardBlocked
                ? '<span style="color:#f87171;font-weight:700;font-size:12px">已拦截，不发布</span>'
                : '<button class="btn btn-success reply-publish-btn" data-reply-publish-index="' + index + '" style="padding:5px 12px;font-size:12px;background:#16a34a;border:1px solid #15803d;color:#fff;border-radius:5px;font-weight:600;cursor:pointer;width:86px;">🚀 确认发布</button>'
                    + '<button class="btn btn-secondary reply-feedback-btn" data-reply-feedback-index="' + index + '" style="padding:3px 8px;font-size:11px;background:#334155;border:1px solid #475569;color:#94a3b8;border-radius:4px;cursor:pointer;width:86px;">仅确认学习</button>'
                    + '<button class="btn btn-secondary reply-ignore-btn" data-reply-ignore-index="' + index + '" style="padding:3px 8px;font-size:11px;background:#1e293b;border:1px solid #475569;color:#f87171;border-radius:4px;cursor:pointer;width:86px;" title="永久忽略此条，跨天不再出现">忽略归档</button>')
            + '</div>'
            + '<div id="' + rowId + '_result" style="margin-top:6px;font-size:11px;color:#94a3b8;line-height:1.45"></div>'
            + '</td>'
            + '</tr>'
    }).join(''));
    tbody.querySelectorAll('textarea[data-feedback-key]').forEach(el => {
        el.addEventListener('focus', () => {
            window.replyQueueEditingSince = Date.now();
        });
        el.addEventListener('input', () => {
            window.replyQueueEditingSince = Date.now();
            const key = el.dataset.feedbackKey;
            window.replyFeedbackDrafts[key] = window.replyFeedbackDrafts[key] || {};
            if (el.id.endsWith('_reply')) window.replyFeedbackDrafts[key].human_reply = el.value;
            if (el.id.endsWith('_basis')) window.replyFeedbackDrafts[key].human_basis = el.value;
        });
    });
    tbody.querySelectorAll('.reply-publish-btn').forEach(btn => {
        btn.addEventListener('mousedown', ev => ev.preventDefault());
        btn.addEventListener('click', () => publishReply(Number(btn.dataset.replyPublishIndex)));
    });
    tbody.querySelectorAll('.reply-feedback-btn').forEach(btn => {
        btn.addEventListener('mousedown', ev => ev.preventDefault());
        btn.addEventListener('click', () => submitReplyFeedback(Number(btn.dataset.replyFeedbackIndex)));
    });
    tbody.querySelectorAll('.reply-ignore-btn').forEach(btn => {
        btn.addEventListener('mousedown', ev => ev.preventDefault());
        btn.addEventListener('click', () => ignoreReplyCandidate(Number(btn.dataset.replyIgnoreIndex)));
    });
}

window.ignoreReplyCandidate = async function(index, reason, skipConfirm) {
    const item = (window.replyWorkQueueItems || [])[index];
    if (!item) return;
    if (!skipConfirm && !(await confirm('永久忽略并核销「' + (item.nickname || '该条消息') + '」？核销后跨天不再出现。'))) {
        return;
    }
    try {
        const res = await api('ignore_reply_candidate', {
            item: item,
            reason: reason || '人工忽略/永久归档',
        });
        if (res && res.success) {
            showToast(res.message || '已永久核销归档', 'success');
            refreshReplyWorkQueue(true);
        } else {
            showToast('核销失败: ' + ((res && res.error) || '未知错误'), 'error');
        }
    } catch (e) {
        showToast('核销异常: ' + (e.message || e), 'error');
    }
};

async function triggerImmediateSocialSync() {
    if (typeof showToast === 'function') {
        showToast('🚀 正在后台拉起抖音与视频号即时全网抓取，请稍候...', 'info');
    }
    try {
        const res = await api('trigger_immediate_social_sync', { platform: 'all' });
        if (res && res.success) {
            showToast(`✅ ${res.message || '全网同步已启动！'}`, 'success');
            setTimeout(() => {
                refreshReplyWorkQueue(true);
            }, 6000);
        } else {
            showToast((res && res.error) || '触发同步失败', 'error');
        }
    } catch (e) {
        showToast('触发同步异常: ' + (e.message || e), 'error');
    }
}

async function refreshReplyWorkQueue(force = false) {
    if (!force && isReplyQueueEditing()) {
        const summaryEl = document.getElementById('replyQueueFilterSummary');
        if (summaryEl && !summaryEl.dataset.baseText) {
            summaryEl.dataset.baseText = summaryEl.textContent || '';
        }
        if (summaryEl) {
            const baseText = summaryEl.dataset.baseText || summaryEl.textContent || '';
            summaryEl.textContent = baseText.replace(/（编辑中.*?）/g, '') + '（编辑中，暂停自动刷新）';
        }
        return;
    }
    const summaryEl = document.getElementById('replyQueueFilterSummary');
    if (summaryEl) {
        summaryEl.dataset.baseText = '';
    }
    const modeEl = document.getElementById('replyQueueModeFilter');
    const mode = modeEl ? modeEl.value : 'active';
    const res = await api('get_reply_work_queue', { mode: mode });
    const tbody = document.getElementById('replyWorkQueueTableBody');
    if (!tbody) return;
    if (!res.success || !(res.queue || []).length) {
        safeSetHTML(tbody, '<tr><td colspan="12" style="padding:20px; text-align:center;">暂无需要人工处理的回复</td></tr>');
        return;
    }
    window.replyWorkQueueAllItems = res.queue;
    updateReplyQueueAccountFilter(res.queue);
    renderReplyWorkQueue(res.queue);
}

async function publishReply(index) {
    const item = (window.replyWorkQueueItems || [])[index];
    if (!item) return;
    if (isHardBlockedReply(item)) {
        showToast('该条已被硬拦截，不能发布', 'error');
        return;
    }
    const rowId = safeRowId(index);
    const replyEl = document.getElementById(rowId + '_reply');
    const basisEl = document.getElementById(rowId + '_basis');
    const resultEl = document.getElementById(rowId + '_result');
    const publishBtn = document.querySelector(`.reply-publish-btn[data-reply-publish-index="${index}"]`);

    const humanReply = replyEl ? replyEl.value.trim() : '';
    const replyToSend = humanReply || (item.draft_reply || '').trim();
    const humanBasis = basisEl ? basisEl.value.trim() : '人工确认直接发布';

    if (!replyToSend) {
        showToast('回复内容为空，请输入实际回复或等待草稿生成', 'error');
        if (replyEl) replyEl.focus();
        return;
    }

    // 点「确认发布」即直接发布，不再弹「调度指令确认」窗口（2026-11-10 用户要求）

    if (publishBtn) {
        publishBtn.disabled = true;
        publishBtn.textContent = '发布中...';
    }
    const pubStartTs = Date.now();
    safeSetHTML(resultEl, '<span style="color:#60a5fa">⏳ 正在执行自动发布... (0s)</span>');
    const pubTimer = setInterval(() => {
        const sec = Math.floor((Date.now() - pubStartTs) / 1000);
        safeSetHTML(resultEl, '<span style="color:#60a5fa">⏳ 正在执行自动发布... (' + sec + 's)</span>');
    }, 1000);

    try {
        const res = await api('publish_reply', {
            item,
            reply_text: replyToSend,
            human_basis: humanBasis
        });
        clearInterval(pubTimer);

        if (!res.success) {
            const err = res.error || '未知错误';
            const isLoginErr = err.includes('扫码') || err.includes('登录态');
            const isNotFoundErr = err.includes('未找到') || err.includes('未在') || err.includes('已中止发送');
            let errHtml = '<span style="color:#f87171">❌ 发布失败: ' + escapeHtml(err) + '</span>';
            if (isLoginErr) {
                const plat = (item.platform || '').includes('微信') || (item.platform || '').includes('视频号') ? 'wechat' : 'douyin';
                const slot = item.account || '1';
                errHtml += '<div style="margin-top:6px;"><button onclick="if(typeof launchAccountLogin===\'function\'){launchAccountLogin(\'' + plat + '\', \'' + slot + '\', \'\')}else{alert(\'请前往顶部点击扫码\')}" style="padding:4px 8px; font-size:11px; background:#2563eb; color:#fff; border:1px solid #1d4ed8; border-radius:4px; cursor:pointer; font-weight:600;">🚀 立即在桌面唤起扫码</button></div>';
            } else if (isNotFoundErr) {
                errHtml += '<div style="margin-top:6px;"><button onclick="ignoreReplyCandidate(' + index + ', \'平台列表已无此会话，一键核销\', true)" style="padding:4px 8px; font-size:11px; background:#7f1d1d; color:#fecaca; border:1px solid #ef4444; border-radius:4px; cursor:pointer; font-weight:600;">🗑️ 平台无此会话，永久核销</button></div>';
            }
            safeSetHTML(resultEl, errHtml);
            if (publishBtn) {
                publishBtn.disabled = false;
                publishBtn.textContent = '🚀 重新发布';
            }
            showToast('发布失败: ' + err, 'error');
            return;
        }

        item.reply_status = '已回复';
        item.sent = true;
        item.actual_reply = replyToSend;
        item.replied_at = res.replied_at || new Date().toISOString();

        const statusCell = resultEl && resultEl.closest('tr') ? resultEl.closest('tr').children[4] : null;
        if (statusCell) {
            safeSetHTML(statusCell, replyStatusBadge(item));
        }

        safeSetHTML(resultEl, '<span style="color:#86efac;font-weight:600">✅ 已成功发布</span><br><span style="color:#94a3b8;font-size:10px">' + escapeHtml(res.replied_at || '') + '</span>');

        if (publishBtn) {
            publishBtn.disabled = true;
            publishBtn.textContent = '✅ 已发布';
            publishBtn.style.background = '#059669';
            publishBtn.style.borderColor = '#047857';
        }

        showToast('已成功发布回复给 ' + (item.nickname || '客户'));

        setTimeout(() => {
            if (typeof refreshReplyStats === 'function') refreshReplyStats();
        }, 1500);

    } catch (e) {
        clearInterval(pubTimer);
        safeSetHTML(resultEl, '<span style="color:#f87171">❌ 异常: ' + escapeHtml(e.message || String(e)) + '</span>');
        if (publishBtn) {
            publishBtn.disabled = false;
            publishBtn.textContent = '🚀 确认发布';
        }
    }
}

async function batchPublishAllPendingReplies() {
    const items = window.replyWorkQueueItems || [];
    const pending = [];
    items.forEach((item, idx) => {
        if ((item.reply_status || '') !== '已回复' && !item.sent) {
            pending.push({ item, idx });
        }
    });

    if (pending.length === 0) {
        showToast('当前队列中没有待发布的条目', 'info');
        return;
    }

    const confirmed = await confirm(`检测到 ${pending.length} 条待回复内容。\n\n为保障账号安全，系统将启用【拟人防风控模式】，在每条发布之间施加 3~6 秒的动态随机间隔。\n\n是否立即开始按序安全发布？`);
    if (!confirmed) return;

    const btn = document.getElementById('btnBatchPublishQueue');
    const originalText = btn ? btn.textContent : '';
    if (btn) {
        btn.disabled = true;
        btn.style.opacity = '0.7';
    }

    let successCount = 0;
    let failCount = 0;

    for (let i = 0; i < pending.length; i++) {
        const { item, idx } = pending[i];
        if (btn) btn.textContent = `🚀 发布中 (${i + 1}/${pending.length})...`;

        const rowId = safeRowId(idx);
        const rowEl = document.getElementById(rowId + '_reply');
        if (rowEl && rowEl.closest('tr')) {
            rowEl.closest('tr').style.outline = '2px solid #38bdf8';
        }

        try {
            await publishReply(idx);
            successCount++;
        } catch (e) {
            failCount++;
        }

        if (rowEl && rowEl.closest('tr')) {
            setTimeout(() => {
                if (rowEl.closest('tr')) rowEl.closest('tr').style.outline = 'none';
            }, 1000);
        }

        if (i < pending.length - 1) {
            const jitter = 3200 + Math.floor(Math.random() * 2800);
            if (btn) btn.textContent = `⏳ 安全等待 (${Math.round(jitter / 100) / 10}s)...`;
            await new Promise(r => setTimeout(r, jitter));
        }
    }

    if (btn) {
        btn.disabled = false;
        btn.textContent = originalText;
        btn.style.opacity = '1';
    }

    showToast(`批量发布执行完毕：成功 ${successCount} 条，失败 ${failCount} 条`, successCount > 0 ? 'success' : 'warning');
}

async function submitReplyFeedback(index) {
    const item = (window.replyWorkQueueItems || [])[index];
    if (!item) return;
    const rowId = safeRowId(index);
    const replyEl = document.getElementById(rowId + '_reply');
    const basisEl = document.getElementById(rowId + '_basis');
    const resultEl = document.getElementById(rowId + '_result');
    const humanReply = replyEl ? replyEl.value.trim() : '';
    const humanBasis = basisEl ? basisEl.value.trim() : '';
    window.replyQueueEditingSince = Date.now();
    safeSetHTML(resultEl, '学习中...');
    const res = await api('submit_reply_feedback', {
        item,
        human_reply: humanReply,
        human_basis: humanBasis
    });
    if (!res.success) {
        safeSetHTML(resultEl, '<span style="color:#f87171">' + escapeHtml(res.error || '提交失败') + '</span>');
        if (replyEl) replyEl.focus();
        return;
    }
    item.draft_reply = res.new_draft || humanReply;
    item.learning_confidence = res.learning_confidence || item.learning_confidence || 0;
    item.learning_rule = res.learning_rule || item.learning_rule || '';
    item.learning_basis = res.learning_basis || item.learning_basis || '';
    item.reply_status = '已回复';
    item.replied_at = res.replied_at || '';
    const statusCell = resultEl && resultEl.closest('tr') ? resultEl.closest('tr').children[4] : null;
    safeSetHTML(statusCell, replyStatusBadge(item));
    if (resultEl) {
        const notes = (res.learning_notes || []).slice(0, 2).map(escapeHtml).join('<br>');
        const profile = res.learning_profile || {};
        const profileText = profile.sample_count ? '<br><span style="color:#93c5fd">累计样本 ' + escapeHtml(profile.sample_count) + ' 条</span>' : '';
        safeSetHTML(resultEl, '<span style="color:#86efac">已学习并生成新草稿</span><br>' + notes + profileText);
    }
    showToast('已记录人工纠正，并更新自主学习画像');
}

function setupReplyQueueFilters() {
    const platformEl = document.getElementById('replyQueuePlatformFilter');
    const accountEl = document.getElementById('replyQueueAccountFilter');
    if (platformEl && !platformEl.dataset.bound) {
        platformEl.dataset.bound = '1';
        platformEl.addEventListener('change', () => {
            captureReplyFeedbackInputs();
            if (accountEl) accountEl.value = '';
            updateReplyQueueAccountFilter(window.replyWorkQueueAllItems || []);
            renderReplyWorkQueue(window.replyWorkQueueAllItems || []);
        });
    }
    if (accountEl && !accountEl.dataset.bound) {
        accountEl.dataset.bound = '1';
        accountEl.addEventListener('change', () => {
            captureReplyFeedbackInputs();
            renderReplyWorkQueue(window.replyWorkQueueAllItems || []);
        });
    }
}

async function refreshCustomerProfiles() {
    const res = await api('get_customer_profiles');
    const tbody = document.getElementById('customerProfilesTableBody');
    if (!tbody) return;
    if (!res.success || !(res.profiles || []).length) {
        safeSetHTML(tbody, '<tr><td colspan="7" style="padding:20px; text-align:center;">暂无客户档案</td></tr>');
        return;
    }
    safeSetHTML(tbody, res.profiles.map(p => {
        const contact = [
            (p.phones || []).length ? '电话: ' + escapeHtml((p.phones || []).join(', ')) : '',
            (p.wechat_ids || []).length ? '微信: ' + escapeHtml((p.wechat_ids || []).join(', ')) : ''
        ].filter(Boolean).join('<br>') || '-'
        const records = (p.conversation_records || []).slice(-12)
        const historyHtml = records.length
            ? '<details><summary style="cursor:pointer;color:#93c5fd">私信记录 ' + escapeHtml(p.conversation_count || records.length) + ' 条</summary><div style="margin-top:6px;display:flex;flex-direction:column;gap:6px;line-height:1.5">' + records.map(r => '<div><span style="color:#94a3b8">' + escapeHtml(r.timestamp || '-') + '</span><br>' + escapeHtml(compactText(r.message || r.raw_text)) + '</div>').join('') + '</div></details>'
            : '<span style="color:#94a3b8">暂无私信记录</span>'
        return '<tr>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(p.last_seen_at) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;text-align:center">' + escapeHtml(p.account) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + escapeHtml(p.nickname) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap;color:#fbbf24">' + escapeHtml(p.status) + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;max-width:190px">' + escapeHtml([p.customer_type, p.resource_category, p.intent_level ? p.intent_level + '意向' : '', p.strategy_stage || '', '采集' + (p.collection_completion_percent || 0) + '%', (p.intents || []).join('、')].filter(Boolean).join(' / ')) + '<br><span style="color:#94a3b8">优先: ' + escapeHtml((p.priority_fields || []).slice(0, 2).join('、') || '-') + '</span><br><span style="color:#94a3b8">已收: ' + escapeHtml((p.collected_fields || []).slice(0, 3).join('、') || '-') + '</span><br><span style="color:#fbbf24">待收: ' + escapeHtml((p.pending_fields || []).slice(0, 3).join('、') || '-') + '</span></td>'
            + '<td style="padding:8px;border:1px solid #334155;white-space:nowrap">' + contact + '</td>'
            + '<td style="padding:8px;border:1px solid #334155;min-width:300px;max-width:460px;white-space:normal">' + escapeHtml(compactText(p.last_message)) + '<div style="margin-top:8px">' + historyHtml + '</div></td>'
            + '</tr>'
    }).join(''));
}

async function exportLeads() { var res = await api('export_leads'); if(res.success) showToast('已导出: ' + res.file_path); }
async function openLeadsFile() { await api('open_leads_file'); }

async function restartBrowser() {
    if(!await confirm('该操作将关闭所有正在运行的自动化 Chrome 窗口，确定吗？')) return;
    const res = await api('restart_browser');
    if(res.success) showToast('浏览器环境已重置');
}

function schedulerStateText(state) {
    const labels = {
        starting: '启动中',
        running: '巡检中',
        cooldown: '账号切换等待',
        sleeping: '等待下轮',
        waiting: '本轮已完成',
        stopped: '已停止',
        error: '异常',
        unknown: '未上报'
    };
    return labels[state] || state || '未上报';
}

function replyStageKey(platform) {
    return platform === 'wechat' ? 'wechat_reply' : 'douyin_reply';
}

function scheduleClock(schedule) {
    if (!schedule) return { inWindow: false, windowDone: false, hhmm: '' };
    return {
        inWindow: !!schedule.current_window,
        hhmm: String(schedule.next_window_at || '').length >= 16 ? String(schedule.next_window_at).slice(11, 16) : '',
    };
}

function windowAlreadyDone(schedule, platform) {
    if (!schedule || !schedule.current_window) return false;
    const doneMap = (schedule.window_done || {})[replyStageKey(platform)] || {};
    return !!doneMap[schedule.current_window];
}

function scheduleWaitText(schedule, platform) {
    const note = schedule && schedule.round_wait && schedule.round_wait[replyStageKey(platform)];
    if (note) return '⏸️ ' + note;
    const clock = scheduleClock(schedule);
    if (clock.inWindow && !windowAlreadyDone(schedule, platform)) return '⏸️ 当前窗口，等待串行安排';
    return clock.hhmm ? `⏸️ 下一窗口 ${clock.hhmm}` : '⏸️ 等待下一窗口';
}

function accountWaitText(schedule, platform) {
    const clock = scheduleClock(schedule);
    if (clock.inWindow && !windowAlreadyDone(schedule, platform)) return '⏸️ 等到本窗口';
    return clock.hhmm ? `⏸️ 等到 ${clock.hhmm}` : '⏸️ 等到下一窗口';
}

function renderSchedulerDetail(platform, detail, schedule) {
    const el = document.getElementById(`${platform}ScheduleDetail`);
    if (!el) return;
    const prefix = platform === 'douyin' ? 'Douyin' : 'Wechat';
    const accountLabel = (accountId) => {
        if (!accountId) return '';
        const name = document.getElementById(`social${prefix}AccName${accountId}`)?.innerText.trim();
        return name ? `${accountId}（${name}）` : String(accountId);
    };
    const mode = schedulerStateText(detail && detail.state);
    const serialText = schedule && schedule.serial_running
        ? '串行总控：' + (schedule.serial_stage || '运行中')
        : '串行总控未运行';
    const nextText = schedule
        ? '下一回复窗口：' + (schedule.next_window_text || '') + ' ' + (schedule.next_window_at || '')
        : '';
    const rows = [
        ['模式：' + mode, serialText],
        [nextText, detail && detail.last_account ? '上次账号：' + accountLabel(detail.last_account) : ''],
        [detail && detail.detail ? '说明：' + detail.detail : '', detail && detail.updated_at ? '更新：' + detail.updated_at : '']
    ].filter(row => row.some(Boolean));
    safeSetHTML(el, rows.map(row => {
        return '<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;line-height:1.6">'
            + '<span>' + escapeHtml(row[0] || '') + '</span>'
            + '<span>' + escapeHtml(row[1] || '') + '</span>'
            + '</div>'
    }).join(''));
}

function renderReplyAccountStatus(platform, accountId, detail, schedulerRunning, schedule) {
    const prefix = platform === 'douyin' ? 'Douyin' : 'Wechat';
    const statusEl = document.getElementById(`social${prefix}Status${accountId}`);
    const btnEl = document.getElementById(`btnStart${prefix}${accountId}`);
    const state = detail && detail.state;
    const isCurrent = String((detail && detail.current_account) || '') === String(accountId);
    const isNext = String((detail && detail.next_account) || '') === String(accountId);
    const isActivelyRunning = schedulerRunning && state === 'running' && isCurrent;
    const serialOwns = !!(schedule && schedule.serial_running);

    if (statusEl) {
        if (isActivelyRunning) {
            statusEl.className = 'status success';
            statusEl.textContent = '🟢 巡检中...';
        } else if (schedulerRunning && state === 'cooldown' && isCurrent) {
            statusEl.className = 'status warning';
            statusEl.textContent = '⏳ 切换冷却...';
        } else if (schedulerRunning && isNext) {
            statusEl.className = 'status warning';
            statusEl.textContent = detail.next_run_at ? '⏳ 下次 ' + detail.next_run_at.slice(11, 16) : '⏳ 等待切换...';
        } else if (schedulerRunning) {
            statusEl.className = 'status info';
            statusEl.textContent = '⏸️ 等待调度...';
        } else if (serialOwns) {
            statusEl.className = 'status warning';
            statusEl.textContent = accountWaitText(schedule, platform);
        } else if (state === 'waiting') {
            statusEl.className = 'status info';
            statusEl.textContent = '⏸️ 本轮已完成';
        } else {
            statusEl.className = 'status info';
            statusEl.textContent = '⏹️ 等待启动...';
        }
    }
    if (btnEl) {
        btnEl.disabled = isActivelyRunning || serialOwns;
    }
}

function paintMasterScheduler(platform, status, schedule, detail) {
    const statusEl = document.getElementById(platform + 'Status');
    const btnEl = document.getElementById(platform === 'douyin' ? 'btnStartDouyin' : 'btnStartWechat');
    if (!statusEl || !btnEl) return;
    const serialOwns = !!(schedule && schedule.serial_running);
    if (status === 'running') {
        statusEl.className = 'status success';
        statusEl.textContent = '🟢 巡检中';
        btnEl.disabled = true;
        return;
    }
    if (serialOwns) {
        statusEl.className = 'status warning';
        statusEl.textContent = scheduleWaitText(schedule, platform);
        btnEl.disabled = true;
        return;
    }
    if (schedule && schedule.serial_offline_alert) {
        statusEl.className = 'status error';
        statusEl.textContent = '🚨 串行总控离线';
        btnEl.disabled = false;
        return;
    }
    const state = detail && detail.state;
    statusEl.className = 'status info';
    statusEl.textContent = state === 'waiting' ? '⏸️ 本轮已完成' : '⏹️ 等待启动...';
    btnEl.disabled = false;
}

function paintLoginBadge(el, hasNickname, evidence) {
    if (!el) return;
    if (evidence === 'verified') {
        el.style.color = '#4ade80';
        el.textContent = '(🟢 今日已核验)';
    } else if (hasNickname) {
        el.style.color = '#fbbf24';
        el.textContent = '(🟡 今日未核验)';
    } else {
        el.style.color = '#fb923c';
        el.textContent = '(🟡 未登录)';
    }
}

function paintLoginEvidence(login) {
    const douyin = (login && login.douyin) || {};
    const wechat = (login && login.wechat) || {};
    for (let i = 1; i <= 3; i++) {
        const douyinName = (document.getElementById(`socialDouyinAccName${i}`)?.textContent || '').trim();
        const wechatName = (document.getElementById(`socialWechatAccName${i}`)?.textContent || '').trim();
        const douyinNamed = douyinName && douyinName !== `账号 ${i}` && !douyinName.startsWith('账号 ');
        const wechatNamed = wechatName && wechatName !== `视频号-${i}` && !wechatName.startsWith('视频号-') && wechatName !== `视频号账号 ${i}`;
        paintLoginBadge(document.getElementById(`socialDouyinLogin${i}`), douyinNamed, douyin[String(i)]);
        paintLoginBadge(document.getElementById(`socialWechatLogin${i}`), wechatNamed, wechat[String(i)]);
    }
}

// 检查恢复巡检调度器运行状态
async function checkSocialSchedulerStatus() {
    try {
        const res = await api('get_social_status', {});
        if (res.success && res.status) {
            const details = res.status.details || {};
            const schedule = res.status.schedule || window._socialSchedule || {};
            window._socialSchedule = schedule;
            renderSchedulerDetail('douyin', details.douyin, schedule);
            renderSchedulerDetail('wechat', details.wechat, schedule);
            paintMasterScheduler('douyin', res.status.douyin, schedule, details.douyin);
            paintMasterScheduler('wechat', res.status.wechat, schedule, details.wechat);
            paintLoginEvidence(res.status.login || {});

            for (let i = 1; i <= 3; i++) {
                renderReplyAccountStatus('douyin', i, details.douyin || {}, res.status.douyin === 'running', schedule);
                renderReplyAccountStatus('wechat', i, details.wechat || {}, res.status.wechat === 'running', schedule);
            }
        }
    } catch(e) {
        console.error('获取巡检状态失败:', e);
    }
}

// 绑定账号昵称。登录勾由当日巡检证据覆盖，昵称文件只提供显示名。
async function updateSocialAccountLogins() {
    try {
        const data = await api('exposure_scheduler_status', {});
        if (data.account_names) {
            for (let i = 1; i <= 3; i++) {
                const nameEl = document.getElementById(`socialDouyinAccName${i}`);
                const name = data.account_names[String(i)] || `账号 ${i}`;
                if (nameEl) nameEl.textContent = name;
            }
        }
        if (data.channels_account_names) {
            for (let i = 1; i <= 3; i++) {
                const nameEl = document.getElementById(`socialWechatAccName${i}`);
                const name = data.channels_account_names[String(i)] || `视频号-${i}`;
                if (nameEl) nameEl.textContent = name;
            }
        }
    } catch (e) {
        console.error('获取账号登录状态失败:', e);
    }
}

// Social Tab Init
function initSocialTab() {
    setupReplyQueueFilters();
    refreshLeads();
    refreshReplyGuardHealth();
    refreshReplyWorkQueue();
    refreshCustomerProfiles();
    refreshStats();
    monitorSocialLogs();
    updateSocialAccountLogins().then(checkSocialSchedulerStatus);

    // 清除旧的定时器
    if (window.socialStatsInterval) clearInterval(window.socialStatsInterval);
    if (window.socialDataInterval) clearInterval(window.socialDataInterval);

    // 1. 轻量高频轮询 (5 秒)：仅检测巡检调度器运行与账号登录状态
    window.socialStatsInterval = setInterval(() => {
        updateSocialAccountLogins().then(checkSocialSchedulerStatus);
    }, 5000);

    // 2. 业务数据分级轮询 (15 秒)：风控健康、待办回复队列、客户档案与统计
    window.socialDataInterval = setInterval(() => {
        refreshStats();
        refreshReplyGuardHealth();
        if (!isReplyQueueEditing()) {
            refreshReplyWorkQueue();
        }
        refreshCustomerProfiles();
    }, 15000);
}

// 页签卸载清理钩子：切换子页签时被 core.js 自动调用，彻底消除后台请求风暴与 SSE 连接泄露
function destroySocialTab() {
    if (window.socialStatsInterval) {
        clearInterval(window.socialStatsInterval);
        window.socialStatsInterval = null;
    }
    if (window.socialDataInterval) {
        clearInterval(window.socialDataInterval);
        window.socialDataInterval = null;
    }
    if (typeof stopLogStream === 'function') {
        stopLogStream('social_douyin');
        stopLogStream('social_wechat');
    }
}

async function resetReplyGuard() {
    if (!await confirm('确定要重置风控并解除所有账号的熔断状态吗？')) return;
    try {
        const res = await api('reset_reply_guard');
        if (res.success) {
            showToast('熔断状态已重置');
            refreshReplyGuardHealth();
        } else {
            showToast('重置失败: ' + res.error, 'error');
        }
    } catch (e) {
        showToast('请求失败: ' + e, 'error');
    }
}

window.refreshReplyWorkQueue = refreshReplyWorkQueue;
window.submitReplyFeedback = submitReplyFeedback;
window.publishReply = publishReply;
window.batchPublishAllPendingReplies = batchPublishAllPendingReplies;
window.initSocialTab = initSocialTab;
window.destroySocialTab = destroySocialTab;
window.resetReplyGuard = resetReplyGuard;
