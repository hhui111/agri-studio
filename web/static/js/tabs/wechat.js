/* WeChat Automation Tab Logic */

let wechatLogInterval = null;
let wechatStatusInterval = null;
let localQueueData = []; // 本地缓存的任务队列数组
let wechatLogAnchor = null; // 清屏锚点：记录清屏时最后一行内容，而非长度偏移
let wechatConsoleCleared = false;

// 敏感字段脱敏：默认只显示头尾，点击可展开完整内容。
// 与 miniprogram.js / api_resource_management.py 的既有惯例保持一致。
function maskPhoneValue(phone) {
    const s = String(phone ?? '').trim();
    if (!s || s === '-') return '-';
    const digits = s.replace(/\D/g, '');
    if (digits.length < 7) return s;
    return `${digits.slice(0, 3)}****${digits.slice(-4)}`;
}

function maskIdCardValue(idCard) {
    const s = String(idCard ?? '').trim();
    if (!s || s === '-') return '-';
    if (s.length < 8) return s;
    return `${s.slice(0, 4)}${'*'.repeat(Math.max(0, s.length - 8))}${s.slice(-4)}`;
}

// 渲染一个可点击展开的脱敏单元格。完整值放 data 属性，点击时才写入 DOM 文本。
function renderMaskedCell(rawValue, maskedValue) {
    const raw = String(rawValue ?? '').trim();
    if (!raw || raw === '-') return '-';
    return `<span class="masked-cell" data-full="${escapeHtml(raw)}" data-masked="${escapeHtml(maskedValue)}" `
        + `onclick="toggleMaskedCell(this)" title="点击展开/收起完整内容" `
        + `style="cursor:pointer; border-bottom:1px dashed rgba(255,255,255,0.25)">${escapeHtml(maskedValue)}</span>`;
}

function toggleMaskedCell(el) {
    if (!el) return;
    const expanded = el.getAttribute('data-expanded') === '1';
    // 用 textContent 赋值，避免完整号码里的特殊字符被当作 HTML 解析
    el.textContent = expanded ? el.getAttribute('data-masked') : el.getAttribute('data-full');
    el.setAttribute('data-expanded', expanded ? '0' : '1');
}

// 页签切走时停掉轮询，防止后台空转与重复计时器
function destroyWechatTab() {
    if (wechatLogInterval) { clearInterval(wechatLogInterval); wechatLogInterval = null; }
    if (wechatStatusInterval) { clearInterval(wechatStatusInterval); wechatStatusInterval = null; }
    if (wechatDraftsInterval) { clearInterval(wechatDraftsInterval); wechatDraftsInterval = null; }
}
window.destroyWechatTab = destroyWechatTab;

async function initWechatTab() {
    console.log("💬 WeChat automation tab initialized");

    // 复用同一套清理逻辑，避免重复进入页签时叠加计时器
    destroyWechatTab();

    // 0. 获取待审微信回复草稿（参照抖音/视频号回复流）
    await getWechatDrafts();
    wechatDraftsInterval = setInterval(() => {
        if (!document.hidden) getWechatDrafts();
    }, 6000);

    // 1. 获取商机线索
    await getWechatLeads();

    // 2. 获取桌面任务队列并渲染
    await getWechatMissionQueue();

    // 3. 启动状态轮询
    checkWechatSchedulerStatus();
    wechatStatusInterval = setInterval(() => {
        if (!document.hidden) checkWechatSchedulerStatus();
    }, 3000);

    // 4. 启动日志轮询
    monitorWechatLogs();
    wechatLogInterval = setInterval(() => {
        if (!document.hidden) monitorWechatLogs();
    }, 2000);
}

// 发送模式开关：勾选真实发送时要求二次确认，避免误点直接发给老乡
async function onWechatAllowSendChange() {
    const chk = document.getElementById('chkWechatAllowSend');
    const hint = document.getElementById('wechatSendModeHint');
    const box = document.getElementById('wechatSendModeBox');
    if (!chk) return;

    if (chk.checked) {
        const ok = await confirm(
            "⚠️ 确认开启真实发送？\n\n"
            + "开启后，机器人拟好的话术会真的发送到老乡的微信里，无法撤回。\n"
            + "建议先用草稿模式跑一轮，确认话术没问题再开启。\n\n"
            + "确定要开启真实发送吗？"
        );
        if (!ok) {
            chk.checked = false;
            onWechatAllowSendChange();
            return;
        }
    }

    if (hint) {
        if (chk.checked) {
            safeSetHTML(hint, '当前为 <b style="color:#f87171">真实发送模式</b>：拟好的话术会<b>真的发送给老乡且无法撤回</b>，请确认话术与授权来源都已核对。');
        } else {
            safeSetHTML(hint, '当前为 <b style="color:#10b981">草稿/演练模式</b>：机器人会完整走一遍识别与拟稿流程，但<b>不会真的把消息发出去</b>，拟好的话术只存进对话记忆供你复核。勾选后才会真实投递。');
        }
    }
    if (box) {
        box.style.background = chk.checked ? 'rgba(248,113,113,0.08)' : 'rgba(251,191,36,0.06)';
        box.style.borderColor = chk.checked ? 'rgba(248,113,113,0.35)' : 'rgba(251,191,36,0.25)';
    }
}

// 当选择的任务意图改变时，如果是自定义则显示输入框
function onTaskGoalChange() {
    const select = document.getElementById('selectTaskGoal');
    const wrapper = document.getElementById('customGoalWrapper');
    if (select && wrapper) {
        if (select.value === 'CUSTOM') {
            wrapper.style.display = 'block';
        } else {
            wrapper.style.display = 'none';
        }
    }
}

// 切换源码编辑框与可视化队列的显示
function toggleWechatQueueView() {
    const textarea = document.getElementById('wechatMissionQueue');
    const visual = document.getElementById('visualQueueList');
    if (textarea && visual) {
        if (textarea.style.display === 'none') {
            // 同步当前内存数据到源码框
            textarea.value = JSON.stringify(localQueueData, null, 2);
            textarea.style.display = 'block';
            visual.style.display = 'none';
        } else {
            // 尝试同步源码框修改回内存数据
            try {
                const parsed = JSON.parse(textarea.value);
                if (Array.isArray(parsed)) {
                    localQueueData = parsed;
                    renderVisualQueue();
                }
            } catch (e) {
                console.error("切换时解析 JSON 失败", e);
            }
            textarea.style.display = 'none';
            visual.style.display = 'flex';
        }
    }
}

// 渲染可视化队列列表
function renderVisualQueue() {
    const container = document.getElementById('visualQueueList');
    if (!container) return;

    if (localQueueData.length === 0) {
        safeSetHTML(container, `<div style="padding:15px; text-align:center; color:var(--dim); font-size:12px">📭 暂无待办任务，可在上方添加</div>`);
        return;
    }

    // 审批状态徽章：让「哪些任务真的会被执行」在界面上一眼可见
    const statusMeta = {
        approved:       { label: '已批准',   color: '#10b981', bg: 'rgba(16,185,129,0.12)' },
        pending_review: { label: '待复核',   color: '#fbbf24', bg: 'rgba(251,191,36,0.12)' },
        draft:          { label: '草稿',     color: '#94a3b8', bg: 'rgba(148,163,184,0.12)' },
        rejected:       { label: '已拒绝',   color: '#f87171', bg: 'rgba(248,113,113,0.12)' },
    };

    let html = '';
    localQueueData.forEach((item, index) => {
        const meta = statusMeta[item.approval_status] || statusMeta.draft;
        const autopilot = item.autopilot_enabled
            ? '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(167,139,250,0.15); color:#a78bfa">无人值守</span>'
            : '';
        const dnc = item.do_not_contact
            ? '<span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(248,113,113,0.15); color:#f87171">勿扰</span>'
            : '';
        html += `
            <div style="display:flex; justify-content:space-between; align-items:center; background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.05); padding:8px 12px; border-radius:6px; font-size:12px">
                <div style="display:flex; flex-direction:column; gap:2px; min-width:0">
                    <span style="font-weight:700; color:#fff">${escapeHtml(item.target)}</span>
                    <span style="color:var(--dim); font-size:11px">意图: ${escapeHtml(item.goal)}</span>
                    <span style="color:var(--dim); font-size:10px">授权: ${escapeHtml(item.consent_source || '未填')}${item.approved_by ? ' · 审批: ' + escapeHtml(item.approved_by) : ''}</span>
                </div>
                <div style="display:flex; align-items:center; gap:6px; flex-shrink:0">
                    ${dnc}
                    ${autopilot}
                    <span style="font-size:10px; padding:1px 5px; border-radius:3px; background:${meta.bg}; color:${meta.color}">${meta.label}</span>
                    <span style="font-size:10px; padding:1px 5px; border-radius:3px; background:rgba(16,185,129,0.1); color:#10b981">
                        优先级: ${escapeHtml(item.priority || (index + 1))}
                    </span>
                    <button onclick="deleteQueueTask(${index})" style="background:none; border:none; color:var(--danger); cursor:pointer; font-size:14px; font-weight:bold" title="删除任务">✕</button>
                </div>
            </div>
        `;
    });
    safeSetHTML(container, html);
}

// 即时话术预演
async function previewOodaDraft() {
    const inputTarget = document.getElementById('inputTaskTarget');
    const selectGoal = document.getElementById('selectTaskGoal');
    const inputCustomGoal = document.getElementById('inputCustomGoal');
    const previewBox = document.getElementById('oodaPreviewBox');
    const previewContent = document.getElementById('oodaPreviewContent');

    const targetName = inputTarget ? inputTarget.value.trim() : '老乡';
    let goalValue = selectGoal ? selectGoal.value : '询问合作意向';
    if (goalValue === 'CUSTOM') {
        goalValue = inputCustomGoal ? inputCustomGoal.value.trim() : '日常沟通';
    }

    if (previewBox && previewContent) {
        previewBox.style.display = 'block';
        previewContent.textContent = '⏳ 正在结合大模型拟定话术...';
    }

    try {
        const res = await api('preview_ooda_reply', { target: targetName, goal: goalValue });
        if (res && res.success && res.preview_reply) {
            if (previewContent) {
                previewContent.textContent = res.preview_reply;
            }
        } else {
            if (previewContent) previewContent.textContent = `⚠️ 预演未成功: ${(res && res.error) || '未知错误'}`;
        }
    } catch (e) {
        if (previewContent) previewContent.textContent = `❌ 预演异常: ${e.message}`;
    }
}

// 快捷从草稿箱或最近线索中填入老乡昵称
function quickFillFromRecent() {
    const inputTarget = document.getElementById('inputTaskTarget');
    if (!inputTarget) return;

    // 优先从草稿列表取最近的老乡
    let candidate = '';
    if (Array.isArray(window.wechatDraftsList) && window.wechatDraftsList.length > 0) {
        candidate = window.wechatDraftsList[0].nickname;
    } else if (Array.isArray(window.wechatLeadsList) && window.wechatLeadsList.length > 0) {
        candidate = window.wechatLeadsList[0].name || window.wechatLeadsList[0].target;
    }

    if (candidate) {
        inputTarget.value = candidate;
        if (typeof showToast === 'function') showToast(`已填入待办老乡：【${candidate}】`, 'info');
    } else {
        inputTarget.value = "张总 11亩股权转让";
        if (typeof showToast === 'function') showToast(`已填入推荐老乡：【张总 11亩股权转让】`, 'info');
    }
}

window.previewOodaDraft = previewOodaDraft;
window.quickFillFromRecent = quickFillFromRecent;

// 添加任务到队列中
function addTaskFromForm() {
    const inputTarget = document.getElementById('inputTaskTarget');
    const selectGoal = document.getElementById('selectTaskGoal');
    const inputCustomGoal = document.getElementById('inputCustomGoal');
    const selectConsent = document.getElementById('selectConsentSource');
    const selectReplyMode = document.getElementById('selectReplyMode');
    const inputApprovedBy = document.getElementById('inputApprovedBy');

    if (!inputTarget || !inputTarget.value.trim()) {
        if (typeof showToast === 'function') showToast("请输入联系人昵称或备注", "warning");
        return;
    }

    let goalValue = selectGoal.value;
    if (goalValue === 'CUSTOM') {
        goalValue = inputCustomGoal ? inputCustomGoal.value.trim() : '';
        if (!goalValue) {
            if (typeof showToast === 'function') showToast("请输入自定义话术内容", "warning");
            return;
        }
    }

    // 审批状态由「是否填了审批人」决定，不再硬编码 approved。
    // 后端 _normalize_wechat_mission 也会做同样的降级校验，两侧一致。
    const approvedBy = inputApprovedBy ? inputApprovedBy.value.trim() : '';
    const isApproved = !!approvedBy;
    const replyMode = selectReplyMode ? selectReplyMode.value : 'reactive_continuous';
    const isContinuous = replyMode === 'reactive_continuous';

    const newTask = {
        target: inputTarget.value.trim(),
        goal: goalValue,
        task_type: goalValue === '采集客户资源建档' ? 'resource_collect' : 'ooda_chat',
        priority: localQueueData.length + 1,
        consent_source: selectConsent ? selectConsent.value : 'inbound_inquiry',
        approval_status: isApproved ? "approved" : "pending_review",
        approved_by: approvedBy,
        approved_at: isApproved ? new Date().toISOString() : "",
        do_not_contact: false,
        channel: "wechat",
        // 只有已批准的任务才允许无人值守执行
        autopilot_enabled: isApproved,
        touch_type: "service_followup",
        reply_mode: replyMode,
        template_id: "default_followup",
        max_touches_per_day: isContinuous ? 20 : 1,
        cooldown_hours: isContinuous ? 0 : 24,
        last_touch_at: "",
        notes: "Studio Web一键添加"
    };

    localQueueData.push(newTask);
    renderVisualQueue();

    // 清空输入框
    inputTarget.value = '';
    if (inputCustomGoal) inputCustomGoal.value = '';

    // 同步到后台 textarea 隐藏框
    const textarea = document.getElementById('wechatMissionQueue');
    if (textarea) {
        textarea.value = JSON.stringify(localQueueData, null, 2);
    }

    if (typeof showToast === 'function') {
        const stateText = isApproved ? '已批准' : '待复核（执行端会跳过，需填审批人）';
        showToast(`任务「${newTask.target}」已添加，状态：${stateText}。别忘了点「保存队列」！`, "info");
    }
}

// 从队列中删除任务
function deleteQueueTask(index) {
    localQueueData.splice(index, 1);
    // 重新排序优先级
    localQueueData.forEach((item, idx) => {
        item.priority = idx + 1;
    });
    renderVisualQueue();
    
    // 同步到 textarea
    const textarea = document.getElementById('wechatMissionQueue');
    if (textarea) {
        textarea.value = JSON.stringify(localQueueData, null, 2);
    }
}

// 可视化保存队列
async function saveVisualQueue() {
    // 确保把 textarea 的当前值解析回 localQueueData (防备用户在源码模式下修改过)
    const textarea = document.getElementById('wechatMissionQueue');
    if (textarea && textarea.style.display !== 'none') {
        try {
            const parsed = JSON.parse(textarea.value);
            if (Array.isArray(parsed)) {
                localQueueData = parsed;
            }
        } catch (e) {
            if (typeof showToast === 'function') showToast("源码 JSON 格式不正确，保存失败：" + e.message, "error");
            return;
        }
    }
    
    try {
        const res = await api('save_wechat_mission_queue', { queue: localQueueData });
        if (res.success) {
            if (typeof showToast === 'function') {
                showToast("任务待办队列已成功同步保存至系统", "success");
            }
            // 重新拉取以确保和后端一致
            await getWechatMissionQueue();
        } else {
            // 回显后端逐条校验结果，而不是笼统一句「保存失败」
            const errors = Array.isArray(res.errors) ? res.errors : [];
            const detail = errors.length ? errors.join('\n') : (res.error || '未知原因');
            if (typeof showToast === 'function') {
                showToast(`保存失败：${errors.length ? errors[0] : detail}`, "error");
            }
            if (errors.length > 1) {
                alert("队列校验未通过，共 " + errors.length + " 条问题：\n\n" + detail);
            }
        }
    } catch (e) {
        console.error(e);
        if (typeof showToast === 'function') showToast(`保存请求失败：${e.message}`, "error");
    }
}

async function startWechatPlatform(mode) {
    const btnId = mode === 'wechat_patrol' ? 'btnStartWechatPatrol' : 'btnStartWechatEmbodied';
    const statusId = mode === 'wechat_patrol' ? 'wechatPatrolStatus' : 'wechatBatchStatus';
    const btn = document.getElementById(btnId);
    const status = document.getElementById(statusId);

    // 发送模式由页签上的总闸决定，默认草稿。后端会据此决定是否给脚本传 --send。
    const allowSendChk = document.getElementById('chkWechatAllowSend');
    const allowSend = !!(allowSendChk && allowSendChk.checked);

    if (btn) btn.disabled = true;
    if (status) {
        status.className = 'status info';
        status.textContent = '正在启动...';
    }
    const consoleDiv = document.getElementById('wechatConsole');
    if (consoleDiv && (consoleDiv.textContent || '').includes('等待任务启动')) {
        safeSetHTML(consoleDiv, '<div style="color:#38bdf8; padding:6px;">🚀 正在拉起 Terminal 派生进程，日志将在数秒内回传...</div>');
    }

    try {
        const res = await api('start_social', { platform: mode, allow_send: allowSend });
        if (res.success) {
            if (status) {
                status.className = 'status success';
                status.textContent = '🟢 运行中';
            }
            if (typeof showToast === 'function') {
                let text = "机器人";
                if (mode === 'wechat_patrol') text = "自动巡逻回复服务";
                else if (mode === 'wechat_embodied') text = "队列批量主动任务";
                const modeText = allowSend ? '真实发送模式' : '草稿/演练模式';
                showToast(`微信 ${text} 已启动（${modeText}）`, 'success');
            }

            // 针对巡逻服务的 15秒倒计时反馈，消除“无响应”心理错觉
            if (mode === 'wechat_patrol') {
                let count = 15;
                if (status) status.textContent = `🟢 运行中 (正在扫网, 约 ${count} 秒完成)`;
                const countdown = setInterval(() => {
                    count--;
                    if (count <= 0) {
                        clearInterval(countdown);
                        checkWechatSchedulerStatus();
                    } else {
                        if (status && status.textContent.includes('运行中')) {
                            status.textContent = `🟢 运行中 (正在扫网, 约 ${count} 秒完成)`;
                        }
                    }
                }, 1000);
            }

            setTimeout(checkWechatSchedulerStatus, 1500);
        } else {
            if (status) {
                status.className = 'status error';
                status.textContent = '❌ 失败: ' + (res.error || '未知原因');
            }
            if (btn) btn.disabled = false;
            if (typeof showToast === 'function') {
                showToast(`启动失败: ${res.error || '未知原因'}`, 'error');
            }
        }
    } catch (e) {
        if (btn) btn.disabled = false;
        if (status) {
            status.className = 'status error';
            status.textContent = '❌ 启动异常';
        }
        if (typeof showToast === 'function') showToast(`启动异常: ${e.message}`, 'error');
        console.error(e);
    }
}

async function stopWechatPlatform(mode) {
    const btnId = mode === 'wechat_patrol' ? 'btnStartWechatPatrol' : 'btnStartWechatEmbodied';
    const statusId = mode === 'wechat_patrol' ? 'wechatPatrolStatus' : 'wechatBatchStatus';
    const btn = document.getElementById(btnId);
    const status = document.getElementById(statusId);

    if (status) {
        status.className = 'status info';
        status.textContent = '正在停止...';
    }

    try {
        const res = await api('stop_social', { platform: mode });
        if (res.success) {
            if (status) {
                status.className = 'status warning';
                status.textContent = '⏹️ 已停止';
            }
            if (btn) btn.disabled = false;
            if (typeof showToast === 'function') {
                showToast("服务已停止", 'info');
            }
            setTimeout(checkWechatSchedulerStatus, 1500);
        } else {
            // 后端返回失败时也要给出反馈，不能静默
            if (status) {
                status.className = 'status error';
                status.textContent = '❌ 停止失败';
            }
            if (btn) btn.disabled = false;
            if (typeof showToast === 'function') {
                showToast(`停止失败: ${res.error || '未知原因'}`, 'error');
            }
        }
    } catch (e) {
        if (status) {
            status.className = 'status error';
            status.textContent = '❌ 停止失败';
        }
        if (typeof showToast === 'function') showToast(`停止异常: ${e.message}`, 'error');
        console.error(e);
    }
}

async function checkWechatSchedulerStatus() {
    try {
        const res = await api('get_social_status');
        if (res.success && res.status) {
            const embodiedStatusVal = res.status['wechat_embodied'];
            const patrolStatusVal = res.status['wechat_patrol'];

            const embodiedBtn = document.getElementById('btnStartWechatEmbodied');
            const embodiedStatus = document.getElementById('wechatBatchStatus');
            const patrolBtn = document.getElementById('btnStartWechatPatrol');
            const patrolStatus = document.getElementById('wechatPatrolStatus');

            const overallStatus = document.getElementById('wechatEmbodiedStatus');

            // 总体状态显示
            if (overallStatus) {
                if (embodiedStatusVal === 'running' || patrolStatusVal === 'running') {
                    overallStatus.className = 'status success';
                    overallStatus.textContent = '🟢 机器人工作中';
                } else {
                    overallStatus.className = 'status warning';
                    overallStatus.textContent = '⏹️ 待命';
                }
            }

            if (embodiedStatus) {
                if (embodiedStatusVal === 'running') {
                    embodiedStatus.className = 'status success';
                    embodiedStatus.textContent = '🟢 运行中';
                    if (embodiedBtn) embodiedBtn.disabled = true;
                } else {
                    embodiedStatus.className = 'status warning';
                    embodiedStatus.textContent = '⏹️ 未启动';
                    if (embodiedBtn) embodiedBtn.disabled = false;
                }
            }

            if (patrolStatus) {
                if (patrolStatusVal === 'running') {
                    patrolStatus.className = 'status success';
                    patrolStatus.textContent = '🟢 运行中';
                    if (patrolBtn) patrolBtn.disabled = true;
                } else {
                    patrolStatus.className = 'status warning';
                    patrolStatus.textContent = '⏹️ 未启动';
                    if (patrolBtn) patrolBtn.disabled = false;
                }
            }
        }
    } catch (e) {
        console.error("Error polling WeChat status:", e);
    }
}

function formatLogsToHtml(logs) {
    if (!logs) return "等待任务启动...";
    const lines = logs.split('\n');
    const formattedLines = lines.map(line => {
        if (!line.trim()) return "";
        let formatted = line;
        
        // Escape HTML
        formatted = formatted
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;");

        // Format timestamps (e.g. 2026-06-04 21:33:07,276)
        formatted = formatted.replace(/^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3})/, '<span style="color: #6b7280;">$1</span>');

        // Color specific log levels
        formatted = formatted.replace(/\[INFO\]/g, '<span style="color: #10b981; font-weight: bold;">[INFO]</span>');
        formatted = formatted.replace(/\[ERROR\]/g, '<span style="color: #f87171; font-weight: bold;">[ERROR]</span>');
        formatted = formatted.replace(/\[WARNING\]/g, '<span style="color: #fbbf24; font-weight: bold;">[WARNING]</span>');

        // Color OODA components
        formatted = formatted.replace(/🧠 \[Brain\]/gi, '<span style="color: #a78bfa; font-weight: bold;">🧠 [Brain]</span>');
        formatted = formatted.replace(/💡 \[Thought\]/gi, '<span style="color: #22d3ee; font-weight: bold;">💡 [Thought]</span>');
        formatted = formatted.replace(/👆 \[Action\]/gi, '<span style="color: #fb923c; font-weight: bold;">👆 [Action]</span>');
        formatted = formatted.replace(/🔍 \[CRITIC\]/gi, '<span style="color: #f472b6; font-weight: bold;">🔍 [CRITIC]</span>');
        formatted = formatted.replace(/👁️ \[Critic\]/gi, '<span style="color: #f472b6; font-weight: bold;">👁️ [Critic]</span>');
        formatted = formatted.replace(/📊 \[AUDIT REPORT\]/gi, '<span style="color: #38bdf8; font-weight: bold;">📊 [AUDIT REPORT]</span>');
        formatted = formatted.replace(/🎯 \[Next Mission\]/gi, '<span style="color: #fb7185; font-weight: bold;">🎯 [Next Mission]</span>');
        formatted = formatted.replace(/💰 \[Ledger\]/gi, '<span style="color: #34d399; font-weight: bold;">💰 [Ledger]</span>');

        // Highlight status values
        formatted = formatted.replace(/Status: Failed/gi, 'Status: <span style="color: #f87171; font-weight: bold;">Failed</span>');
        formatted = formatted.replace(/Status: Success/gi, 'Status: <span style="color: #34d399; font-weight: bold;">Success</span>');

        if (formatted.includes('❌') || formatted.includes('Failed')) {
            return `<div style="background: rgba(248, 113, 113, 0.05); padding: 2px 4px; border-radius: 4px; display: inline-block; width: 100%; box-sizing: border-box;">${formatted}</div>`;
        }
        if (formatted.includes('✅') || formatted.includes('Success')) {
            return `<div style="background: rgba(52, 211, 153, 0.05); padding: 2px 4px; border-radius: 4px; display: inline-block; width: 100%; box-sizing: border-box;">${formatted}</div>`;
        }
        
        return `<div>${formatted}</div>`;
    });
    return formattedLines.join('');
}

async function monitorWechatLogs() {
    try {
        // scope 必须是 wechat_desktop：'wechat' 返回的是视频号回复调度器的日志，
        // 与本页签的桌面具身自动化是两个不同业务。
        const res = await api('get_social_logs', { scope: 'wechat_desktop' });
        if (res.success && typeof res.logs === 'string') {
            const consoleDiv = document.getElementById('wechatConsole');
            if (!consoleDiv) return;

            let logsText = res.logs;
            // 保存本次的完整原文，供清屏时取「最后一行」作为锚点
            consoleDiv.dataset.raw = logsText;

            // 清屏用「锚点行」而非长度偏移：后端 tail 是固定行数的滑动窗口，
            // 返回内容的长度不单调递增，用长度做 substring 会把截取位置切在行中间。
            if (wechatConsoleCleared && wechatLogAnchor) {
                const idx = logsText.lastIndexOf(wechatLogAnchor);
                if (idx >= 0) {
                    logsText = logsText.slice(idx + wechatLogAnchor.length);
                } else {
                    // 锚点已滚出窗口，说明后面全是新日志，直接全量显示并解除清屏态
                    wechatConsoleCleared = false;
                    wechatLogAnchor = null;
                }
            }

            if (wechatConsoleCleared && !logsText.trim()) {
                safeSetHTML(consoleDiv, `<div style="color:var(--dim); text-align:center; padding-top:20px; font-family:sans-serif;">📟 控制台已清屏，等待新日志输出...</div>`);
                return;
            }

            safeSetHTML(consoleDiv, formatLogsToHtml(logsText));
            consoleDiv.scrollTop = consoleDiv.scrollHeight;
        }
    } catch (e) {
        console.error("Error polling WeChat logs:", e);
    }
}

function clearWechatConsole() {
    const consoleDiv = document.getElementById('wechatConsole');
    if (consoleDiv) {
        safeSetHTML(consoleDiv, `<div style="color:var(--dim); text-align:center; padding-top:20px; font-family:sans-serif;">📟 控制台已清屏，等待新日志输出...</div>`);
    }
    // 记录当前日志的最后一行作为锚点，下次只显示这一行之后的内容
    const text = (consoleDiv && consoleDiv.dataset.raw) || '';
    const lines = text.split('\n').filter(l => l.trim());
    wechatLogAnchor = lines.length ? lines[lines.length - 1] : null;
    wechatConsoleCleared = true;
}

function flywheelLeadRow(lead) {
    const statusText = String(lead.status || '');
    const hung = lead.matched === true || statusText.includes('已挂资源');
    let st = hung ? '已挂资源' : '次日答疑';
    if (lead.stage === 'resource_created' || statusText.includes('已转为AR')) {
        st = `已转AR档案${lead.ylh_id ? ' (' + lead.ylh_id + ')' : ''}`;
    }
    return {
        id: lead.id || '-',
        time: lead.ts || lead.time || '',
        platform: lead.platform ? (lead.platform === 'wechat' ? '视频号' : '抖音') : '短视频',
        nickname: lead.speaker || '未知用户',
        phone: lead.phone || '',
        id_card: '',
        intent: String(lead.message || '').slice(0, 80),
        status: st,
    };
}

async function renderCommentContactMetric(tbody) {
    const table = tbody.closest('table');
    if (!table || !table.parentNode) return;
    let box = document.getElementById('ccCommentContactMetric');
    if (!box) {
        box = document.createElement('div');
        box.id = 'ccCommentContactMetric';
        box.style.cssText = 'padding:10px 12px; margin-bottom:10px; border:1px solid rgba(255,255,255,0.08); border-radius:8px; font-size:13px';
        table.parentNode.insertBefore(box, table);
    }
    try {
        const m = await api('client_conversion_comment_metrics', { days: 30 });
        if (!m || !m.success) throw new Error('no data');
        const rate = m.conversion_rate_pct === null ? '暂无' : `${m.conversion_rate_pct}%`;
        box.textContent = `核心指标 · 近 ${m.days} 天评论转联系方式：${rate}（${m.with_contact} / ${m.comments}）。其中 ${m.comments_without_source} 条评论没有来源证据。${m.denominator_note}`;
    } catch (_) {
        box.textContent = '核心指标读取失败，请稍后刷新';
    }
}

async function getWechatLeads() {
    const tbody = document.getElementById('wechatLeadsTableBody');
    if (!tbody) return;
    renderCommentContactMetric(tbody);
    
    try {
        const res = await api('get_wechat_leads');
        const crmLeads = (res && res.success && Array.isArray(res.leads)) ? res.leads : [];
        let flywheelLeads = [];
        try {
            const localRes = await api('client_conversion_list_leads', { limit: 80 });
            if (localRes && localRes.success && Array.isArray(localRes.leads)) {
                flywheelLeads = localRes.leads.map(flywheelLeadRow);
            }
        } catch (_) {}
        const rows = crmLeads.concat(flywheelLeads);
        if (rows.length === 0) {
            safeSetHTML(tbody, `<tr><td colspan="8" style="padding:20px; text-align:center; color:var(--dim)">📭 暂未发现微信抓取的意向商机线索</td></tr>`);
            return;
        }

        let html = '';
        rows.forEach(lead => {
            const statusText = String(lead.status ?? '');
            const statusColor = (statusText.includes('已录入') || statusText.includes('已挂资源')) ? '#10b981' : '#f59e0b';
            html += `
                <tr style="border-bottom:1px solid rgba(255,255,255,0.03)">
                    <td style="padding:10px 8px; font-family:monospace; color:var(--accent)">
                        <span style="cursor:pointer; text-decoration:underline" onclick="copyToClipboard('${escapeHtml(lead.id)}')" title="点击复制">${escapeHtml(lead.id)}</span>
                    </td>
                    <td style="padding:10px 8px; color:var(--dim)">${escapeHtml(formatTime(lead.time))}</td>
                    <td style="padding:10px 8px">${escapeHtml(lead.platform)}</td>
                    <td style="padding:10px 8px; font-weight:600">${escapeHtml(lead.nickname)}</td>
                    <td style="padding:10px 8px; font-family:monospace">${renderMaskedCell(lead.phone, maskPhoneValue(lead.phone))}</td>
                    <td style="padding:10px 8px; font-family:monospace; font-size:11px">${renderMaskedCell(lead.id_card, maskIdCardValue(lead.id_card))}</td>
                    <td style="padding:10px 8px; color:var(--dim)" title="${escapeHtml(lead.intent)}">${escapeHtml(lead.intent)}</td>
                    <td style="padding:10px 8px; color:${statusColor}; font-weight:600">${escapeHtml(lead.status)}</td>
                </tr>
            `;
        });
        safeSetHTML(tbody, html);
    } catch (e) {
        // 用 textContent 承载异常文本，避免后端错误信息被当作 HTML 解析
        safeSetHTML(tbody, `<tr><td colspan="8" style="padding:20px; text-align:center; color:var(--danger)"></td></tr>`);
        const cell = tbody.querySelector('td');
        if (cell) cell.textContent = `❌ 读取数据失败: ${e.message}`;
    }
}

async function getWechatMissionQueue() {
    const textarea = document.getElementById('wechatMissionQueue');
    if (!textarea) return;
    
    try {
        const res = await api('get_wechat_mission_queue');
        if (res.success && res.queue) {
            localQueueData = res.queue;
            textarea.value = JSON.stringify(res.queue, null, 2);
            renderVisualQueue();
        }
    } catch (e) {
        console.error("Failed to load mission queue:", e);
    }
}

async function saveMissionQueue() {
    // 兼容原按钮直接触发的情况
    await saveVisualQueue();
}

async function exportWechatLeads() {
    try {
        const res = await api('export_wechat_leads');
        if (res.success && res.file_path) {
            if (typeof showToast === 'function') {
                showToast(`导出成功！Excel 已存至: ${res.file_path}`, 'success');
            }
        } else {
            if (typeof showToast === 'function') {
                showToast(`导出失败: ${res.error || '未知原因'}`, 'error');
            }
        }
    } catch (e) {
        if (typeof showToast === 'function') showToast(`导出异常: ${e.message}`, 'error');
        console.error(e);
    }
}

async function openWechatLeadsFolder() {
    try {
        const res = await api('open_wechat_leads_folder');
        if (res.success) {
            if (typeof showToast === 'function') {
                showToast("线索文件夹已成功在 Mac Finder 中打开", 'info');
            }
        } else {
            // 目录不存在时后端会返回 success:false，必须提示而不是静默失败
            if (typeof showToast === 'function') {
                showToast(res.error || "线索文件夹打开失败", 'error');
            }
        }
    } catch (e) {
        if (typeof showToast === 'function') showToast(`打开失败: ${e.message}`, 'error');
        console.error(e);
    }
}

// 辅助方法：格式化时间
function formatTime(isoStr) {
    if (!isoStr || isoStr === '-') return '-';
    try {
        const d = new Date(isoStr);
        if (isNaN(d.getTime())) return isoStr;
        const pad = (n) => String(n).padStart(2, '0');
        return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
    } catch (e) {
        return isoStr;
    }
}

// 辅助方法：点击复制
function copyToClipboard(text) {
    if (!text || text === '-') return;
    copyText(text);
}

// ==================== 微信老乡沟通待审草稿箱 ====================
let wechatDraftsInterval = null;
window.wechatDraftsList = [];

async function getWechatDrafts() {
    const tbody = document.getElementById('wechatDraftsTableBody');
    if (!tbody) return;

    try {
        let drafts = [];
        const res = await api('get_wechat_reply_drafts', { limit: 50 });
        if (res && res.success && Array.isArray(res.drafts)) {
            drafts = res.drafts;
        } else {
            // 兜底从 get_reply_work_queue 中过滤
            const qRes = await api('get_reply_work_queue', { limit: 80 });
            if (qRes && qRes.success && Array.isArray(qRes.queue)) {
                drafts = qRes.queue.filter(i => (i.platform === '微信' || i.platform === '微信客户端'));
            }
        }

        window.wechatDraftsList = drafts;

        if (drafts.length === 0) {
            safeSetHTML(tbody, `<tr><td colspan="8" style="padding:20px; text-align:center; color:var(--dim)">📭 暂无待审微信回复草稿（启动自动巡逻回复后，检测到未读消息会自动拟稿并汇总至此处）</td></tr>`);
            return;
        }

        let html = '';
        drafts.forEach((item, index) => {
            const rowId = `wechat_draft_${index}`;
            const timeStr = String(item.time || item.timestamp || '').replace('T', ' ');
            const draftText = String(item.draft_reply || '').trim();
            const originalMsg = String(item.message || item.raw_text || '').trim();
            const intentBadge = (item.intent_level === '高')
                ? '<span style="color:#f87171; background:rgba(248,113,113,0.15); padding:2px 6px; border-radius:4px; font-weight:700">🔥 高意向</span>'
                : '<span style="color:#10b981; background:rgba(16,185,129,0.15); padding:2px 6px; border-radius:4px">常规咨询</span>';

            html += `
                <tr style="border-bottom:1px solid rgba(255,255,255,0.05)">
                    <td style="padding:8px; text-align:center; font-weight:700; color:#e2e8f0">${index + 1}</td>
                    <td style="padding:8px; font-weight:600; color:#34d399">
                        <span>${escapeHtml(item.nickname || '老乡')}</span>
                        <div style="font-size:10px; color:var(--dim); margin-top:2px">${escapeHtml(item.source_type || '私信')}</div>
                    </td>
                    <td style="padding:8px; font-size:11px; color:#94a3b8">${escapeHtml(timeStr)}</td>
                    <td style="padding:8px; max-width:220px; word-break:break-all; line-height:1.4; color:#e2e8f0">
                        ${escapeHtml(originalMsg)}
                    </td>
                    <td style="padding:8px; text-align:center">${intentBadge}</td>
                    <td style="padding:8px; max-width:240px; word-break:break-all; line-height:1.45; color:#a7f3d0">
                        ${escapeHtml(draftText)}
                    </td>
                    <td style="padding:8px">
                        <textarea id="${rowId}_reply" placeholder="在此微调或直接编辑你想发送的内容..." style="width:100%; min-height:64px; background:#0f172a; color:#fff; border:1px solid #334155; border-radius:4px; padding:6px; font-size:12px; resize:vertical; box-sizing:border-box">${escapeHtml(draftText)}</textarea>
                    </td>
                    <td style="padding:8px; text-align:center">
                        <div style="display:flex; flex-direction:column; gap:6px; align-items:center">
                            <button class="btn btn-primary" onclick="publishWechatDraft(${index})" style="width:96px; padding:4px 8px; font-size:11px; background:#10b981; border:1px solid #059669; font-weight:700; cursor:pointer" title="确认后通过桌面微信具身驱动投递">🚀 确认投递</button>
                            <button class="btn btn-secondary" onclick="copyWechatDraftText(${index})" style="width:96px; padding:3px 8px; font-size:11px; background:#1e293b; border:1px solid #475569; color:#94a3b8; cursor:pointer" title="复制话术自行在微信中粘贴发送">📋 复制话术</button>
                        </div>
                        <div id="${rowId}_result" style="margin-top:4px; font-size:10px; color:#94a3b8"></div>
                    </td>
                </tr>
            `;
        });
        safeSetHTML(tbody, html);
    } catch (e) {
        console.error("加载微信草稿异常:", e);
        safeSetHTML(tbody, `<tr><td colspan="8" style="padding:20px; text-align:center; color:var(--danger)">❌ 加载微信草稿失败: ${escapeHtml(e.message)}</td></tr>`);
    }
}

async function publishWechatDraft(index) {
    const item = (window.wechatDraftsList || [])[index];
    if (!item) return;

    const rowId = `wechat_draft_${index}`;
    const textarea = document.getElementById(`${rowId}_reply`);
    const resultDiv = document.getElementById(`${rowId}_result`);
    const replyText = (textarea ? textarea.value : item.draft_reply || '').trim();

    if (!replyText) {
        if (typeof showToast === 'function') showToast("回复内容不能为空", "warning");
        return;
    }

    if (resultDiv) {
        resultDiv.textContent = '⏳ 正在具身投递...';
        resultDiv.style.color = '#fbbf24';
    }

    try {
        const res = await api('publish_reply', {
            item: item,
            reply_text: replyText,
            human_basis: '微信沟通待审草稿箱人工核验投递'
        });

        if (res && res.success) {
            if (resultDiv) {
                resultDiv.textContent = '✅ 已成功发送';
                resultDiv.style.color = '#10b981';
            }
            if (typeof showToast === 'function') {
                showToast(`已成功向【${item.nickname}】投递微信回复！`, "success");
            }
            setTimeout(getWechatDrafts, 1500);
        } else {
            const err = (res && res.error) || '投递未完成';
            if (resultDiv) {
                resultDiv.textContent = `❌ ${err}`;
                resultDiv.style.color = '#f87171';
            }
            if (typeof showToast === 'function') {
                showToast(`微信投递失败: ${err}`, "error");
            }
        }
    } catch (e) {
        if (resultDiv) {
            resultDiv.textContent = `❌ 异常: ${e.message}`;
            resultDiv.style.color = '#f87171';
        }
        if (typeof showToast === 'function') {
            showToast(`请求异常: ${e.message}`, "error");
        }
    }
}

function copyWechatDraftText(index) {
    const rowId = `wechat_draft_${index}`;
    const textarea = document.getElementById(`${rowId}_reply`);
    const item = (window.wechatDraftsList || [])[index];
    const text = (textarea ? textarea.value : (item ? item.draft_reply : '')).trim();

    if (!text) {
        if (typeof showToast === 'function') showToast("暂无话术可复制", "warning");
        return;
    }

    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => {
            if (typeof showToast === 'function') showToast("话术已复制到剪贴板，可直接在微信中粘贴发送！", "success");
        }).catch(() => {
            fallbackWechatCopy(text);
        });
    } else {
        fallbackWechatCopy(text);
    }
}

function fallbackWechatCopy(text) {
    const ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try {
        document.execCommand('copy');
        if (typeof showToast === 'function') showToast("话术已复制到剪贴板！", "success");
    } catch (_) {}
    document.body.removeChild(ta);
}

window.getWechatDrafts = getWechatDrafts;
window.publishWechatDraft = publishWechatDraft;
window.copyWechatDraftText = copyWechatDraftText;

