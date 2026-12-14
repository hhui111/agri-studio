/* Daily Operations Cockpit Frontend Controller (P2 Business Logic) */

/** 跳到「📹 短视频运营助手」页签（A 空态引导按钮用） */
function jumpToCreatorTab() {
    try {
        if (typeof switchTab === 'function') {
            switchTab('creator-management');
            return;
        }
    } catch (e) { /* ignore */ }
    // 兜底：尝试点顶层 tab 按钮
    const btn = document.querySelector('[data-tab="creator-management"]');
    if (btn) btn.click();
    else showToast('无法自动跳转，请手动打开「短视频矩阵 → 账号运营」', 'info');
}

async function initOpsCockpitTab() {
    console.log("[Cockpit] Initializing business orchestration cockpit tab...");
    // 聚焦经营变现、待办流、Hermes契约与全军团基础设施审计
    await Promise.all([
        loadXiaoyuDecisionCard().catch(e => console.warn('[Cockpit] loadXiaoyuDecisionCard failed', e)),
        loadDailyOpsData().catch(e => console.warn('[Cockpit] loadDailyOpsData failed', e)),
        loadHermesDutyBoard().catch(e => console.warn('[Cockpit] loadHermesDutyBoard failed', e)),
        loadServicePlane().catch(e => console.warn('[Cockpit] loadServicePlane failed', e)),
        loadGhRadar().catch(e => console.warn('[Cockpit] loadGhRadar failed', e)),
        loadRobotQuality().catch(e => console.warn('[Cockpit] loadRobotQuality failed', e)),
        loadDiskStatus().catch(e => console.warn('[Cockpit] loadDiskStatus failed', e)),
    ]);
    if (!window._hermesDutyTimer) {
        window._hermesDutyTimer = window.setInterval(() => {
            if (typeof isStudioSubTabVisible === 'function' && !isStudioSubTabVisible('ops-cockpit')) return;
            loadHermesDutyBoard().catch(() => {});
            loadServicePlane().catch(() => {});
            loadDiskStatus().catch(() => {});
        }, 60000);
    }
}

// ── 存储空间与系统运行水位监控 ──────────────────────────────
async function loadDiskStatus() {
    const badge = document.getElementById('diskStatusBadge');
    const bar = document.getElementById('diskProgressBar');
    const usageText = document.getElementById('diskUsageText');
    const cleanableText = document.getElementById('diskCleanableText');
    const ledgersSummary = document.getElementById('diskLedgersSummary');
    if (!badge || !bar) return;

    try {
        const res = await api('system_disk_status');
        if (!res || !res.success) {
            badge.textContent = '读取失败';
            badge.style.color = '#f87171';
            return;
        }

        const d = res.disk;
        if (ledgersSummary) {
            ledgersSummary.textContent = `8大机器人台账: ${res.ledgers_total || '轻量'}`;
        }
        if (cleanableText) {
            cleanableText.textContent = `可瘦身临时缓存：${res.cleanable_total_str || '0 B'}`;
        }
        if (usageText) {
            usageText.textContent = `已用 ${d.used_str} / 总共 ${d.total_str}（可用 ${d.free_str}）`;
        }

        const pct = d.used_percent;
        bar.style.width = `${pct}%`;

        if (d.status === 'critical') {
            badge.textContent = `⚠️ 严重紧张 (<10GB)`;
            badge.style.background = 'rgba(185,28,28,0.12)';
            badge.style.borderColor = 'rgba(185,28,28,0.4)';
            badge.style.color = '#b91c1c';
            bar.style.background = 'linear-gradient(90deg, #f59e0b, #ef4444)';
        } else if (d.status === 'warning') {
            badge.textContent = `⚡ 低水位预警 (<15GB)`;
            badge.style.background = 'rgba(154,52,18,0.12)';
            badge.style.borderColor = 'rgba(154,52,18,0.35)';
            badge.style.color = '#9a3412';
            bar.style.background = 'linear-gradient(90deg, #38bdf8, #f59e0b)';
        } else {
            badge.textContent = `🟢 容量正常 (${d.free_str} 可用)`;
            badge.style.background = 'rgba(4,120,87,0.12)';
            badge.style.borderColor = 'rgba(4,120,87,0.35)';
            badge.style.color = '#047857';
            bar.style.background = 'linear-gradient(90deg, #38bdf8, #818cf8)';
        }
    } catch (err) {
        console.warn('[DiskStatus] Load failed', err);
    }
}

async function triggerDiskClean() {
    if (!await confirm('确定执行一键安全瘦身吗？\n\n将清理：\n- OpenClaw 瞬时视觉截屏与工作区 tmp\n- 自动化 Chrome 网络临时缓存（Cache_Data）\n- npm npx 历史执行缓存\n- 8899 轮转备份日志\n\n（严格保护：绝不触碰任何机器人运行台账、业务资产与代码）')) {
        return;
    }
    const badge = document.getElementById('diskStatusBadge');
    if (badge) badge.textContent = '⏳ 正在瘦身…';
    try {
        const res = await api('system_disk_clean');
        if (res && res.success) {
            alert(`🎉 瘦身完成！共安全释放 ${res.result.total_freed_str} 空间。`);
            await loadDiskStatus();
        } else {
            alert(`瘦身失败: ${res?.error || '未知异常'}`);
            await loadDiskStatus();
        }
    } catch (err) {
        alert(`请求异常: ${err.message || err}`);
        await loadDiskStatus();
    }
}

window.loadDiskStatus = loadDiskStatus;
window.triggerDiskClean = triggerDiskClean;

// ── 🚀 辉哥月入 20,000+ 元搞钱作战室（小芋科学计划 · Top 3 行动卡 · 实战反馈闭环） ────────
window._moneyScriptsStore = {};

async function loadChairmanMoneyPlan(force = false) {
    const grid = document.getElementById('moneyTop3ActionsGrid');
    const badge = document.getElementById('moneyTargetBadge');
    const curRevEl = document.getElementById('moneyCurrentRev');
    const tgtRevEl = document.getElementById('moneyTargetRev');
    const pctEl = document.getElementById('moneyProgressPct');
    const pipeEl = document.getElementById('moneyPipelineVal');
    const fbCntEl = document.getElementById('moneyFeedbackCount');
    const barEl = document.getElementById('moneyProgressBar');
    const tiersRow = document.getElementById('moneyThreeTiersRow');
    const allGrid = document.getElementById('allP0PlaybooksGrid');
    if (!grid) return;

    const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
    try {
        const res = await api('commercial_daily_actions', { force: !!force });
        if (!res || !res.success) {
            safeSetHTML(grid, `<div style="color:#b91c1c;font-size:12px">搞钱行动卡读取失败：${esc(res?.error || '未知错误')}</div>`);
            return;
        }
        const ms = res.monthly_summary || {};
        const curRev = Number(ms.current_revenue || 0);
        const tgtRev = Number(ms.monthly_target || 20000);
        const pct = Number(ms.progress_pct || 0);
        const pipeVal = Number(ms.pipeline_expected_value || 22650);

        if (badge) badge.textContent = `${ms.status || '火力全开逼单中'} · P0带号线索 ${ms.p0_leads_count || 7} 条`;
        if (curRevEl) curRevEl.textContent = `¥${curRev.toLocaleString()}`;
        if (tgtRevEl) tgtRevEl.textContent = `¥${tgtRev.toLocaleString()}`;
        if (pctEl) pctEl.textContent = `${pct}%`;
        if (pipeEl) pipeEl.textContent = `¥${pipeVal.toLocaleString()}`;
        if (fbCntEl) fbCntEl.textContent = `${ms.feedback_count || 0}`;
        if (barEl) barEl.style.width = `${Math.max(6, Math.min(100, pct))}%`;

        if (tiersRow && Array.isArray(ms.three_tiers)) {
            let tHtml = '';
            for (const t of ms.three_tiers) {
                tHtml += `<div style="padding:8px 10px; border-radius:8px; background:rgba(16,185,129,0.06); border:1px solid rgba(16,185,129,0.2)">
                    <div style="font-weight:700; color:#047857; margin-bottom:2px">${esc(t.name)}</div>
                    <div style="font-size:11px; color:var(--dim)">目标：<b>${esc(t.target_range)}</b> ｜ 在途预期：<b style="color:#b45309">¥${Number(t.pipeline_value||0).toLocaleString()}</b></div>
                    <div style="font-size:11px; color:var(--text); margin-top:2px">${esc(t.active_anchors || t['active_ anchors'] || '')}</div>
                </div>`;
            }
            safeSetHTML(tiersRow, tHtml);
        }

        window._moneyScriptsStore = {};
        let aHtml = '';
        for (const act of (res.actions || [])) {
            const aid = act.action_id || `act_${act.slot}`;
            const scriptTxt = act.copy_script || act.recommended_pitch || '';
            window._moneyScriptsStore[aid] = scriptTxt;
            const fb = act.latest_feedback;
            const fbHtml = fb ? `<div style="margin-top:8px; padding:7px 9px; border-radius:7px; background:rgba(245,158,11,0.12); border:1px solid rgba(245,158,11,0.35); font-size:11px">
                <div style="font-weight:700; color:#b45309">${esc(fb.counter_badge || fb.feedback_type)} <span style="font-weight:normal; color:var(--dim)">(${esc((fb.timestamp||'').slice(11,16))})</span></div>
                <div style="color:var(--text); margin-top:2px">💡 <b>小芋进化对策</b>：${esc(fb.next_move || '')}</div>
            </div>` : '';

            aHtml += `<div style="padding:12px 14px; border-radius:11px; background:var(--card); border:1px solid rgba(16,185,129,0.32); display:flex; flex-direction:column; justify-content:space-between; gap:8px">
                <div>
                    <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:4px">
                        <span style="font-size:11px; font-weight:700; padding:2px 8px; border-radius:6px; background:rgba(16,185,129,0.15); color:#047857">${esc(act.priority)} · ${esc(act.tier || act.category)}</span>
                        <span style="font-size:12px; font-weight:800; color:#b45309">预期 +¥${Number(act.potential_revenue||0).toLocaleString()}</span>
                    </div>
                    <div style="font-size:13.5px; font-weight:700; color:var(--text); margin-bottom:4px">${esc(act.title)}</div>
                    <div style="font-size:11.5px; color:#0369a1; font-weight:600; margin-bottom:4px">📞 联系方式：<code>${esc(act.contact || '见下方详情')}</code></div>
                    <div style="font-size:11.5px; color:var(--dim); line-height:1.45; margin-bottom:6px">${esc(act.action_detail || act.context_pain || '')}</div>
                    <div style="background:var(--inset); border:1px solid var(--border); border-radius:7px; padding:8px; font-size:11.5px; color:var(--text); max-height:110px; overflow-y:auto; white-space:pre-wrap; line-height:1.45">${esc(scriptTxt)}</div>
                    ${fbHtml}
                </div>
                <div style="display:flex; flex-direction:column; gap:6px; margin-top:4px">
                    <button type="button" class="btn btn-secondary btn-small" onclick="copyMoneyPitchScript('${esc(aid)}')" style="width:100%; font-size:12px; padding:6px 10px; background:rgba(16,185,129,0.15); border-color:#059669; color:#047857; font-weight:700; cursor:pointer">
                        📋 一键复制逼单话术（发微信/短信）
                    </button>
                    <div style="display:flex; gap:4px; flex-wrap:wrap; align-items:center">
                        <span style="font-size:10.5px; color:var(--dim)">实战反馈：</span>
                        <button type="button" class="btn btn-secondary btn-small" onclick="submitMoneyActionFeedback('${esc(aid)}','${esc(act.customer_name)}','已约面谈')" style="font-size:10.5px; padding:2px 7px">🤝 已约面谈</button>
                        <button type="button" class="btn btn-secondary btn-small" onclick="submitMoneyActionFeedback('${esc(aid)}','${esc(act.customer_name)}','客户嫌贵')" style="font-size:10.5px; padding:2px 7px">💸 客户嫌贵</button>
                        <button type="button" class="btn btn-secondary btn-small" onclick="submitMoneyActionFeedback('${esc(aid)}','${esc(act.customer_name)}','需寄样')" style="font-size:10.5px; padding:2px 7px">📦 需寄样/资料</button>
                        <button type="button" class="btn btn-secondary btn-small" onclick="submitMoneyActionFeedback('${esc(aid)}','${esc(act.customer_name)}','未接通')" style="font-size:10.5px; padding:2px 7px">📵 未接通</button>
                    </div>
                </div>
            </div>`;
        }
        safeSetHTML(grid, aHtml);

        if (allGrid && Array.isArray(res.p0_playbook_cards)) {
            let pHtml = '';
            for (const c of res.p0_playbook_cards) {
                const cid = c.card_id;
                window._moneyScriptsStore[cid] = c.copy_script || '';
                pHtml += `<div style="padding:10px 12px; border-radius:9px; background:var(--card); border:1px solid var(--border); font-size:11.5px; display:flex; flex-direction:column; justify-content:space-between; gap:6px">
                    <div>
                        <div style="display:flex; justify-content:space-between; font-weight:700; color:#047857; margin-bottom:3px">
                            <span>${esc(c.priority)} · ${esc(c.customer_name)}</span>
                            <span style="color:#b45309">+¥${Number(c.potential_revenue||0).toLocaleString()}</span>
                        </div>
                        <div style="color:#0369a1; font-size:11px; margin-bottom:4px">📞 ${esc(c.contact)} ｜ 📍 ${esc(c.location_scale)}</div>
                        <div style="background:var(--inset); border:1px solid var(--border); border-radius:6px; padding:6px; font-size:11px; max-height:90px; overflow-y:auto; white-space:pre-wrap">${esc(c.copy_script)}</div>
                    </div>
                    <div style="display:flex; gap:6px; align-items:center; justify-content:space-between">
                        <button type="button" class="btn btn-secondary btn-small" onclick="copyMoneyPitchScript('${esc(cid)}')" style="font-size:11px; padding:4px 10px; border-color:#059669; color:#047857; font-weight:600">📋 复制话术</button>
                        <div style="display:flex; gap:4px">
                            <button type="button" class="btn btn-secondary btn-small" onclick="submitMoneyActionFeedback('${esc(cid)}','${esc(c.customer_name)}','已约面谈')" style="font-size:10px; padding:2px 6px">已约</button>
                            <button type="button" class="btn btn-secondary btn-small" onclick="submitMoneyActionFeedback('${esc(cid)}','${esc(c.customer_name)}','客户嫌贵')" style="font-size:10px; padding:2px 6px">嫌贵</button>
                            <button type="button" class="btn btn-secondary btn-small" onclick="submitMoneyActionFeedback('${esc(cid)}','${esc(c.customer_name)}','需寄样')" style="font-size:10px; padding:2px 6px">寄样</button>
                        </div>
                    </div>
                </div>`;
            }
            safeSetHTML(allGrid, pHtml);
        }
    } catch (e) {
        console.warn('[MoneyWarRoom] load failed', e);
    }
}

async function copyMoneyPitchScript(actionId) {
    const txt = (window._moneyScriptsStore || {})[actionId] || '';
    if (!txt) {
        if (typeof showToast === 'function') showToast('未找到对应话术文本', 'warning');
        return;
    }
    try {
        await navigator.clipboard.writeText(txt);
        if (typeof showToast === 'function') {
            showToast('✅ 逼单话术已复制到剪贴板！可直接粘贴发送微信/短信', 'success');
        } else {
            alert('✅ 逼单话术已复制到剪贴板！');
        }
    } catch (e) {
        const ta = document.createElement('textarea');
        ta.value = txt;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
        if (typeof showToast === 'function') showToast('✅ 逼单话术已复制到剪贴板！', 'success');
    }
}

async function submitMoneyActionFeedback(actionId, customerName, feedbackType) {
    try {
        const res = await api('commercial_action_feedback', {
            action_id: actionId,
            customer_name: customerName,
            feedback_type: feedbackType,
        });
        if (res && res.success) {
            const fb = res.feedback || {};
            if (typeof showToast === 'function') {
                showToast(`🎯 已记录【${feedbackType}】！小芋对策：${fb.next_move || ''}`, 'success');
            }
            if (fb.follow_up_script) {
                window._moneyScriptsStore[actionId] = fb.follow_up_script;
            }
            await loadChairmanMoneyPlan(true);
        }
    } catch (e) {
        alert(`反馈提交失败: ${e.message || e}`);
    }
}

function toggleAllP0Playbooks() {
    const drawer = document.getElementById('allP0PlaybooksDrawer');
    if (!drawer) return;
    drawer.style.display = (drawer.style.display === 'none' || !drawer.style.display) ? 'block' : 'none';
}

async function promptRecordDealModal() {
    const cname = window.prompt('请输入成交/收定金客户名称（例如：青白江赵庄主 / 佛山圭域卢工 / 农场主老周）：', '');
    if (!cname) return;
    const amtStr = window.prompt(`请输入【${cname}】本次入账金额（元）：`, '2000');
    const amt = parseFloat(amtStr || '0');
    if (!amt || amt <= 0) return;
    const dtype = window.prompt('请输入收入类型（居间服务费 / 实勘包装费 / UQD液冷货款 / 老程定额代算费）：', '居间服务费') || '居间服务费';
    try {
        const res = await api('commercial_record_deal', {
            customer_name: cname,
            deal_amount: amt,
            deal_type: dtype,
            note: '辉哥于8899搞钱作战室手动登记入账',
        });
        if (res && res.success) {
            if (typeof showToast === 'function') {
                showToast(`🎉 恭喜辉哥！已入账 ¥${amt.toLocaleString()}，本月累计 ¥${Number(res.current_revenue||0).toLocaleString()}`, 'success');
            }
            await loadChairmanMoneyPlan(true);
            await loadDailyOpsData();
        }
    } catch (e) {
        alert(`登记入账失败: ${e.message || e}`);
    }
}

window.loadChairmanMoneyPlan = loadChairmanMoneyPlan;
window.copyMoneyPitchScript = copyMoneyPitchScript;
window.submitMoneyActionFeedback = submitMoneyActionFeedback;
window.toggleAllP0Playbooks = toggleAllP0Playbooks;
window.promptRecordDealModal = promptRecordDealModal;

// ── 小芋 机器人质量统一考核 ────────────────────────────────
async function loadRobotQuality() {
    const box = document.getElementById('robotQualityBody');
    const sel = document.getElementById('rqDate');
    if (!box) return;
    const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
    const G = {A: '#047857', B: '#075985', C: '#9a3412', D: '#b91c1c'};
    const LI = {fresh: '🟢', stale: '🟡', dead: '🟠', frozen: '🔴', missing: '⚫'};
    try {
        if (sel && !sel.options.length) {
            const hr = await fetch('/api/xiaoyu/robot-quality/history').then(r => r.json());
            (hr.files || []).forEach(f => {
                const o = document.createElement('option');
                o.value = f.date; o.textContent = f.date;
                sel.appendChild(o);
            });
            sel.addEventListener('change', loadRobotQuality);
        }
        const date = sel?.value || '';
        const res = await fetch(`/api/xiaoyu/robot-quality/latest${date ? `?date=${date}` : ''}`).then(r => r.json());
        if (res?.error) {
            safeSetHTML(box, `<span style="color:#fda4af">${esc(res?.error || '考核不可用')}</span>`);
            return;
        }
        const s = res.summary || {};
        let html = `<div style="margin-bottom:10px;display:flex;gap:14px;flex-wrap:wrap;font-size:12px">
            <span style="color:var(--dim)">考核日 ${esc(res.date)} · ${esc(res.generated_at)}</span>
            <span style="color:${G.A}">A ${s.A||0}</span><span style="color:${G.B}">B ${s.B||0}</span>
            <span style="color:${G.C}">C ${s.C||0}</span><span style="color:${G.D}">D ${s.D||0}</span>
            <span style="color:#fb923c">🔔 待核预警 ${s.open_alerts||0}</span></div>`;
        html += '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:10px">';
        for (const r of res.robots || []) {
            const c = G[r.grade] || 'var(--dim)';
            html += `<div style="border:1px solid ${c}55;border-radius:10px;padding:10px 12px;background:rgba(255,255,255,.02)">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
                    <b style="color:${c}">${r.grade} · ${esc(r.name)}</b><b style="color:${c};font-size:15px">${r.score}</b>
                </div>
                <div style="color:var(--dim);font-size:11px;margin-bottom:6px">${esc(r.role)}</div>`;
            for (const f of r.facts || []) html += `<div style="font-size:11px">📌 ${esc(f)}</div>`;
            for (const d of r.deductions || [])
                html += `<div style="font-size:11px;color:#fca5a5;margin-top:2px">🔻 -${d.pts} ${esc(d.code)}：${esc(d.evidence)}</div>`;
            const warns = (r.alerts_open || []).filter(a => a.level !== 'watch');
            for (const a of warns)
                html += `<div style="font-size:11px;color:#fcd34d;margin-top:2px">🔔[待核] ${esc(a.evidence)}</div>`;
            const watchN = (r.alerts_open || []).filter(a => a.level === 'watch').length;
            html += `<div style="margin-top:6px;font-size:11px;color:var(--dim)">`
                + (r.ledgers || []).map(l => `${LI[l.status]||'⚪'}${esc(l.label)}`).join('　');
            if (watchN) html += `　<span style="color:#94a3b8">watch×${watchN}</span>`;
            html += `</div></div>`;
        }
        html += '</div>';
        safeSetHTML(box, html);
    } catch (e) {
        safeSetHTML(box, `<span style="color:#fda4af">考核加载失败：${esc(e.message)}</span>`);
    }
}

// ── 小芋 GitHub 业务技术雷达 ──────────────────────────────
async function loadGhRadar() {
    const box = document.getElementById('ghRadarBody');
    const sel = document.getElementById('ghRadarDate');
    if (!box) return;
    try {
        if (sel && !sel.options.length) {
            const hr = await fetch('/api/xiaoyu/github-radar/history').then(r => r.json());
            (hr.files || []).forEach(f => {
                const o = document.createElement('option');
                o.value = f.date; o.textContent = f.date;
                sel.appendChild(o);
            });
            sel.addEventListener('change', loadGhRadar);
        }
        const date = sel?.value || '';
        const res = await fetch(`/api/xiaoyu/github-radar/latest${date ? `?date=${date}` : ''}`).then(r => r.json());
        if (res?.error) {
            safeSetHTML(box, `<span style="color:#fda4af">${res?.error || '雷达不可用'}</span>`);
            return;
        }
        const adopted = {};
        (res.adopted || []).forEach(a => { adopted[a.full_name] = a; });
        let html = `<div style="margin-bottom:8px;color:var(--dim);font-size:11px">侦查日期 ${res.date} ${res.generated_at ? '· ' + res.generated_at : ''} · API 调用 ${res.api_calls} 次 · 采纳登记 ${res.adopted?.length || 0} 个</div>`;
        html += '<div style="display:flex;flex-direction:column;gap:10px">';
        for (const g of res.groups || []) {
            if (g.error) { html += `<div style="color:#fda4af">⚠️ ${g.biz}：${g.error}</div>`; continue; }
            const all = [...(g.rising || []), ...(g.mature || [])];
            if (!all.length) continue;
            html += `<details open style="border:1px solid var(--border);border-radius:8px;background:rgba(255,255,255,.02)"><summary style="cursor:pointer;padding:6px 10px;font-weight:700;color:#bae6fd">${g.biz}（${all.length}）</summary><div style="padding:4px 10px 8px;display:flex;flex-direction:column;gap:4px">`;
            for (const x of all) {
                const tag = g.rising?.includes(x) ? '🐣' : '🏛️';
                const ad = adopted[x.full_name];
                const badge = ad ? `<span style="font-size:10px;padding:1px 7px;border-radius:5px;margin-left:6px;background:${ad.decision === '试用' ? '#0f2a1d' : ad.decision === '观察' ? '#3b2f10' : '#3a1420'};color:${ad.decision === '试用' ? '#86efac' : ad.decision === '观察' ? '#fcd34d' : '#fda4af'}">${ad.decision}</span>` : '';
                const why = ad ? `<div style="color:var(--dim);font-size:11px;margin-left:20px">小芋：${ad.note || ''}</div>` : '';
                html += `<div style="line-height:1.5">${tag} ⭐${x.stars} <a href="${x.url}" target="_blank" style="color:#7dd3fc">${x.full_name}</a> <span style="color:var(--dim)">${x.language || ''} · ${x.license || '无LICENSE'} · 更新${x.pushed_at}</span>${badge}<div style="color:var(--dim);font-size:11px;margin-left:20px">${x.description || ''}</div>${why}</div>`;
            }
            html += '</div></details>';
        }
        html += '</div>';
        safeSetHTML(box, html);
    } catch (e) {
        safeSetHTML(box, `<span style="color:#fda4af">雷达加载失败：${e.message}</span>`);
    }
}

function destroyOpsCockpitTab() {
    if (window._hermesDutyTimer) {
        window.clearInterval(window._hermesDutyTimer);
        window._hermesDutyTimer = null;
    }
}
window.destroyOpsCockpitTab = destroyOpsCockpitTab;

function collectDailyPathConfigFromUI() {
    const realCount = Math.max(0, Math.min(12, parseInt(document.getElementById('pathRealCount')?.value, 10) || 0));
    const aiCount = Math.max(0, Math.min(12, parseInt(document.getElementById('pathAiCount')?.value, 10) || 0));
    // 说明：voice_role / source_credibility_threshold / policy_issue_base / poster_number_base
    // 等字段目前驾驶舱 UI 未提供输入控件，交由后端 load_path_config 保留原值。
    return {
        real_count: realCount,
        ai_count: aiCount,
        real_cover: {
            cover_type: document.getElementById('pathRealCoverType')?.value || 'poster',
            ending_type: document.getElementById('pathRealEndingType')?.value || 'remotion',
        },
        ai_cover: {
            cover_type: (document.getElementById('pathAiCoverType')?.value === 'poster' ? 'auto' : (document.getElementById('pathAiCoverType')?.value || 'auto')),
            ending_type: (document.getElementById('pathAiEndingType')?.value === 'remotion' ? 'auto' : (document.getElementById('pathAiEndingType')?.value || 'auto')),
        },
        unique_materials_per_video: true,
        // 驾驶舱入口固定自动确认AI素材合成；手动兜底走「矩阵发布」页
        require_ai_media_confirmation: false,
    };
}

function applyDailyPathConfigToUI(cfg) {
    if (!cfg) return;
    const r = document.getElementById('pathRealCount');
    const a = document.getElementById('pathAiCount');
    if (r) r.value = cfg.real_count ?? 1;
    if (a) a.value = cfg.ai_count ?? 2;
    const rc = document.getElementById('pathRealCoverType');
    const re = document.getElementById('pathRealEndingType');
    const ac = document.getElementById('pathAiCoverType');
    const ae = document.getElementById('pathAiEndingType');
    if (rc) rc.value = (cfg.real_cover || {}).cover_type || 'poster';
    if (re) re.value = (cfg.real_cover || {}).ending_type || 'remotion';
    if (ac) {
        let val = (cfg.ai_cover || {}).cover_type || 'auto';
        if (val === 'poster') val = 'auto';
        ac.value = val;
    }
    if (ae) {
        let val = (cfg.ai_cover || {}).ending_type || 'auto';
        if (val === 'remotion') val = 'auto';
        ae.value = val;
    }
    updatePathTotalHint();
}

function updatePathTotalHint() {
    const r = parseInt(document.getElementById('pathRealCount')?.value, 10) || 0;
    const a = parseInt(document.getElementById('pathAiCount')?.value, 10) || 0;
    const el = document.getElementById('pathTotalHint');
    if (el) el.textContent = String(r + a);
}

function renderDailyPathConfigDesc(plan) {
    const el = document.getElementById('dailyPathConfigDesc');
    if (!plan) return;
    window._dailyPathPlan = plan;
    if (!el) return;
    const img = plan.ai_image_count ?? '?';
    const vid = plan.ai_video_count ?? '?';
    const res = plan.ai_video_resolution || '720p';
    const dur = plan.ai_video_duration ?? 6;
    const eng = plan.ai_video_engine === 'lightning' || plan.ai_video_engine === 'lightai' ? 'Lightning AI' : (plan.ai_video_engine === 'vibes' ? 'Vibes' : (plan.ai_video_engine === 'seedance' || plan.ai_video_engine === 'volcengine' ? '火山Ark' : 'Grok'));
    const uniq = plan.unique_materials_per_video === false ? '关' : '开';
    const variant = plan.account_variant_disabled ? '；差异化已关闭（每选题1条）' : '';
    el.textContent = `真实素材 / AI 素材各自数量与封面片尾独立；当前 AI 路径每条：${img} 图 + ${vid} 条 ${res}/${dur}s 视频（${eng}）；合成时素材全局去重（${uniq}）互不共用${variant}`;
}

async function loadDailyPathConfig() {
    try {
        const res = await api('get_daily_path_config');
        if (res && res.success) {
            applyDailyPathConfigToUI(res.config || res.plan);
            renderDailyPathConfigDesc(res.plan);
        }
    } catch (e) {
        console.warn('[PathConfig] load failed', e);
    }
}

async function saveDailyPathConfig() {
    try {
        const config = collectDailyPathConfigFromUI();
        if (config.real_count + config.ai_count < 1) {
            showToast('真实 + AI 路径数量之和至少为 1', 'error');
            return;
        }
        const res = await api('save_daily_path_config', { config });
        if (res && res.success) {
            applyDailyPathConfigToUI(res.config);
            showToast('双路径配置已保存', 'success');
        } else {
            showToast(res?.error || '保存失败', 'error');
        }
    } catch (e) {
        showToast('保存失败: ' + e.message, 'error');
    }
}

async function loadDailyOpsData(force = false) {
    try {
        // force=true 跳过服务端 45s 短缓存（手动「刷新数据」时用）
        const res = await api('daily_ops_status', force ? { force: true } : {});
        if (res && res.success) {
            renderCockpitData(res.status);
        } else {
            showToast("拉取经营数据失败: " + (res?.error || "服务无响应"), "error");
        }
    } catch (e) {
        console.error("[Cockpit] Failed to load daily ops data:", e);
        showToast("渲染数据异常: " + e.message, "error");
    }
}

/** 驾驶舱手动刷新：强制拉最新 */
async function refreshDailyOpsData() {
    await Promise.all([
        loadDailyOpsData(true),
        loadHermesDutyBoard(true).catch(() => {}),
        loadServicePlane(true).catch(() => {}),
    ]);
}

const HANDOFF_KIND = { script: '口播', comment: '评论', publish: '成片' };
const JUDGE_EFFECT = { keep: '沿用原结论', review: '待复审', suggest: '建议，未改队列' };
const JUDGE_CHOICE = { pass: '可发', block: '拦截', unclear: '说不清', supply: '供', demand: '求', eligible: '可进待发', hold: '先别发' };

async function loadServicePlane(force) {
    const briefEl = document.getElementById('morningBriefBody');
    if (!briefEl) return;
    const res = await api('service_plane_status', force ? { force: true } : {});
    if (!res || !res.success) {
        safeSetHTML(briefEl, `<div style="color:#f87171">${escapeHtml(res?.error || '晨报读取失败')}</div>`);
        return;
    }
    renderMorningBrief(res.morning || {});
    renderHandoffs(res.handoffs || [], res.owners || {});
    renderJudgments(res.judgments || {});
}

function renderMorningBrief(brief) {
    const headline = document.getElementById('morningBriefHeadline');
    const body = document.getElementById('morningBriefBody');
    if (headline) {
        headline.textContent = brief.headline || '';
        headline.style.color = (brief.attention_count || 0) ? '#9a3412' : 'var(--dim)';
    }
    if (!body) return;
    const lines = brief.lines || [];
    if (!lines.length) {
        safeSetHTML(body, '<div style="color:var(--dim)">没有已开启的 Hermes 钟</div>');
        return;
    }
    safeSetHTML(body, lines.map(line => {
        const hot = /失败|假成功|过期/.test(line)
        return `<div style="padding:4px 0; border-bottom:1px solid var(--border); color:${hot ? '#9a3412' : 'var(--text)'}">${escapeHtml(line)}</div>`
    }).join(''));
}

function renderHandoffs(rows, owners) {
    const select = document.getElementById('handoffOwner');
    if (select && !select.dataset.ready) {
        safeSetHTML(select, Object.entries(owners).map(([id, label]) =>
            `<option value="${escapeHtml(id)}">${escapeHtml(label)}</option>`
        ).join(''));
        select.dataset.ready = '1';
    }
    const box = document.getElementById('handoffList');
    if (!box) return;
    if (!rows.length) {
        safeSetHTML(box, '<div style="color:var(--dim)">还没有交接单</div>');
        return;
    }
    const color = { '待办': '#fbbf24', '待回执': '#fbbf24', '待辉哥确认': '#60a5fa', '待验收': '#60a5fa', '完成': '#34d399', '阻塞': '#f87171' };
    safeSetHTML(box, rows.slice(0, 12).map(row => `
        <div style="border-left:3px solid ${color[row.status] || '#94a3b8'}; padding:6px 8px; background:rgba(255,255,255,0.02); border-radius:6px">
            <div><b>${escapeHtml(row.owner_label || row.owner || '')}</b> · ${escapeHtml(row.status || '')}${row.stage ? ` · ${escapeHtml(row.stage)}` : ''} · ${escapeHtml(row.goal || '')}</div>
            <div style="color:var(--dim); margin-top:2px">证据 ${escapeHtml(row.evidence || '')} · 完成标准 ${escapeHtml(row.done_when || '')} · 禁止 ${escapeHtml(row.forbidden || '')}</div>
        </div>
    `).join(''));
}

function renderJudgments(view) {
    const policy = document.getElementById('judgePolicy');
    const box = document.getElementById('judgeReview');
    if (policy && view.policy) policy.textContent = view.policy;
    if (!box) return;
    const pending = view.pending || 0;
    const review = view.recent || [];
    if (!review.length && !pending) {
        safeSetHTML(box, '<div style="color:var(--dim)">还没有入队的口播、评论或成片</div>');
        return;
    }
    const head = `<div style="color:var(--dim)">待判断 ${pending} 条${view.key_ready ? '' : ' · 未配置判断密钥'}</div>`;
    const items = review.slice(0, 8).map(row => {
        const judged = row.judgment || {};
        const effect = JUDGE_EFFECT[judged.effect] || row.error || row.status || '';
        const choice = JUDGE_CHOICE[judged.choice] || judged.choice || '—';
        return `<div>${escapeHtml(HANDOFF_KIND[row.kind] || row.kind)} · 原结论 ${escapeHtml(row.regex_label || '')} · ${escapeHtml(choice)} · ${escapeHtml(effect)}${row.subject ? ' · ' + escapeHtml(row.subject) : ''}</div>`;
    }).join('');
    safeSetHTML(box, head + items);
}

async function saveServiceHandoff() {
    const payload = {
        owner: document.getElementById('handoffOwner')?.value || '',
        status: document.getElementById('handoffStatus')?.value || '待办',
        goal: document.getElementById('handoffGoal')?.value || '',
        evidence: document.getElementById('handoffEvidence')?.value || '',
        done_when: document.getElementById('handoffDone')?.value || '',
        forbidden: document.getElementById('handoffForbidden')?.value || '',
    };
    const res = await api('service_handoff_save', payload);
    if (!res?.success) {
        showToast(res?.error || '交接没有记下', 'error');
        return;
    }
    ['handoffGoal', 'handoffEvidence', 'handoffDone', 'handoffForbidden'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = '';
    });
    showToast('交接已记在今日经营', 'success');
    renderHandoffs(res.handoffs || [], {});
}

async function runServiceJudge() {
    const res = await api('service_judge_run', { limit: 3 });
    if (!res?.success && res?.error) {
        showToast(res.error, 'error');
    } else {
        showToast(res?.message || '本轮判断结束', res?.errors ? 'error' : 'success');
    }
    if (res?.judgments) renderJudgments(res.judgments);
    else await loadServicePlane(true);
}

window.loadServicePlane = loadServicePlane;
window.saveServiceHandoff = saveServiceHandoff;
window.runServiceJudge = runServiceJudge;

function hermesVerdictColor(verdict) {
    if (verdict === 'ok') return '#047857';
    if (verdict === 'false_success' || verdict === 'narrative') return '#9a3412';
    if (verdict === 'failed') return '#b91c1c';
    if (verdict === 'stale') return '#9a3412';
    if (verdict === 'scheduled') return '#075985';
    return '#3e5148';
}

async function loadHermesDutyBoard(force) {
    const box = document.getElementById('hermesDutyBoard');
    const summaryEl = document.getElementById('hermesDutySummary');
    if (!box) return;
    try {
        const res = await api('hermes_duty_status', force ? { force: true } : {});
        if (!res || !res.success) {
            safeSetHTML(box, `<div style="color:#f87171;padding:12px">${escapeHtml(res?.error || '值班表读取失败')}</div>`);
            return;
        }
        const s = res.summary || {};
        if (summaryEl) {
            summaryEl.textContent = `在跑 ${s.enabled || 0} · 假成功 ${s.false_success || 0} · 只有叙述 ${s.narrative || 0} · 失败 ${s.failed || 0} · 过期 ${s.stale || 0} · 暂停 ${s.paused || 0}`;
            summaryEl.style.color = (s.false_success || s.narrative || s.failed) ? '#9a3412' : 'var(--dim)';
        }
        renderHermesCalendar(res.calendar);
        const jobs = res.jobs || [];
        if (!jobs.length) {
            safeSetHTML(box, '<div style="color:var(--dim);padding:12px;text-align:center">jobs.json 为空</div>');
            return;
        }
        safeSetHTML(box, jobs.map(job => {
            const color = hermesVerdictColor(job.verdict)
            const reasons = (job.reasons || []).map(r => escapeHtml(r)).join('；')
            const arts = (job.artifacts || []).map(a => {
                const mark = a.ok ? '✓' : '✗'
                return `${mark} ${escapeHtml(a.label)} ${escapeHtml(a.mtime || '无')}`
            }).join(' · ')
            const exec = job.execution || {}
            const id = escapeHtml(job.id || '')
            const pauseBtn = job.can_pause ? `<button type="button" class="btn btn-secondary btn-small" data-hermes-job="${id}" data-hermes-control="pause" onclick="hermesDutyControl(event)" style="font-size:11px;padding:3px 8px">暂停</button>` : ''
            const resumeBtn = job.can_resume ? `<button type="button" class="btn btn-secondary btn-small" data-hermes-job="${id}" data-hermes-control="resume" onclick="hermesDutyControl(event)" style="font-size:11px;padding:3px 8px">恢复</button>` : ''
            const runBtn = `<button type="button" class="btn btn-secondary btn-small" data-hermes-job="${id}" data-hermes-control="run" onclick="hermesDutyControl(event)" style="font-size:11px;padding:3px 8px">立即跑</button>`
            const traceBtn = job.trace_id ? `<button type="button" class="btn btn-secondary btn-small" data-hermes-trace="${escapeHtml(job.trace_id)}" onclick="hermesLineageLookup(event)" style="font-size:11px;padding:3px 8px">查链路</button>` : ''
            return `<details style="border:1px solid ${color}33; border-left:3px solid ${color}; border-radius:8px; background:rgba(255,255,255,0.02); padding:8px 10px">
                <summary style="cursor:pointer; display:flex; gap:8px; align-items:center; flex-wrap:wrap">
                    <span style="color:${color}; font-weight:700; min-width:52px">${escapeHtml(job.verdict_label || job.verdict || '')}</span>
                    <span style="font-weight:650">${escapeHtml(job.name || job.id)}</span>
                    <span style="font-size:11px; color:var(--dim)">${escapeHtml(job.schedule || '')}</span>
                    <span style="font-size:11px; color:var(--dim); margin-left:auto">上次 ${escapeHtml(job.last_run_at || '无')} · ${escapeHtml(job.owner || '')}</span>
                </summary>
                <div style="margin-top:8px; font-size:12px; color:var(--dim); display:flex; flex-direction:column; gap:4px">
                    <div>任务 <code>${id}</code> · last_status=${escapeHtml(job.last_status || '—')} · 产出 ${escapeHtml(job.output?.class || 'missing')} ${job.output?.bytes ? job.output.bytes + 'B' : ''}</div>
                    ${job.trace_id ? `<div>trace <code>${escapeHtml(job.trace_id)}</code></div>` : ''}
                    ${reasons ? `<div style="color:${color}">${reasons}</div>` : '<div>契约通过</div>'}
                    ${arts ? `<div>产物：${arts}</div>` : ''}
                    ${exec.id ? `<div>最近执行 ${escapeHtml(exec.status || '')} · ${escapeHtml(String(exec.duration_s ?? ''))}s · 投递 ${escapeHtml(exec.delivery_outcome || '—')}</div>` : ''}
                    ${job.output?.preview ? `<div style="white-space:nowrap; overflow:hidden; text-overflow:ellipsis">${escapeHtml(job.output.preview)}</div>` : ''}
                    <div style="display:flex; gap:6px; flex-wrap:wrap; margin-top:4px">${pauseBtn}${resumeBtn}${runBtn}${traceBtn}</div>
                    <div data-hermes-lineage="${id}" style="display:none"></div>
                </div>
            </details>`
        }).join(''));
    } catch (e) {
        safeSetHTML(box, `<div style="color:#f87171;padding:12px">${escapeHtml(e.message || '值班表异常')}</div>`);
    }
}
window.loadHermesDutyBoard = loadHermesDutyBoard;

function renderHermesCalendar(calendar) {
    const el = document.getElementById('hermesCalendar');
    if (!el) return;
    if (!calendar) {
        el.textContent = '日历暂无数据';
        return;
    }
    const sources = calendar.sources || [];
    const slots = calendar.slots || [];
    const byHour = {};
    slots.forEach(slot => {
        const h = Number(slot.hour);
        if (!Number.isFinite(h)) return;
        (byHour[h] || (byHour[h] = [])).push(slot);
    });
    const hours = [];
    for (let h = 0; h < 24; h += 1) {
        const n = (byHour[h] || []).length;
        hours.push(`<div style="flex:1; min-width:0; text-align:center">
            <div style="font-size:10px; color:var(--dim)">${String(h).padStart(2, '0')}</div>
            <div style="height:8px; border-radius:4px; background:${n ? 'rgba(251,191,36,0.55)' : 'rgba(148,163,184,0.18)'}" title="${n} 项"></div>
        </div>`);
    }
    const sourceHtml = sources.map(src => {
        const alive = src.alive ? '#34d399' : '#94a3b8';
        const note = src.note ? ` · ${escapeHtml(src.note)}` : '';
        const count = src.count != null ? ` · ${src.count} 槽` : '';
        return `<span style="color:${alive}">● ${escapeHtml(src.label)}${count}${note}</span>`;
    }).join('　');
    const conflictHtml = (calendar.conflicts || []).map(c =>
        `<div style="color:#fb923c; margin-top:6px">⚠ ${escapeHtml(c)}</div>`
    ).join('');
    const upcoming = slots.slice(0, 8).map(s =>
        `<span style="display:inline-block; margin:2px 6px 0 0; padding:2px 6px; border-radius:10px; background:rgba(255,255,255,0.05)">${escapeHtml(String(s.at || '').slice(11, 16))} ${escapeHtml(s.name || '')}</span>`
    ).join('');
    safeSetHTML(el, `<div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; margin-bottom:8px">
        <span>未来 24h 五套钟</span>
        <span style="font-size:11px">${sourceHtml}</span>
      </div>
      <div style="display:flex; gap:2px">${hours.join('')}</div>
      <div style="margin-top:8px">${upcoming || '<span>暂无即将触发的 Hermes 槽</span>'}</div>
      ${conflictHtml}`);
}

async function hermesDutyControl(ev) {
    if (ev) {
        ev.preventDefault();
        ev.stopPropagation();
    }
    const btn = ev?.currentTarget;
    const jobId = btn?.getAttribute('data-hermes-job') || '';
    const control = btn?.getAttribute('data-hermes-control') || '';
    if (!jobId || !control) return;
    const labels = { pause: '暂停', resume: '恢复', run: '立即跑（排队到下一 tick，可能耗模型额度）' };
    if (!await window.confirm(`确认${labels[control] || control}：${jobId}？`)) return;
    try {
        const res = await api('hermes_duty_control', { job_id: jobId, control });
        if (!res?.success) {
            showToast(res?.error || '操作失败', 'error');
            return;
        }
        showToast(res.message || '已提交', 'success');
        await loadHermesDutyBoard(true);
    } catch (e) {
        showToast(e.message || '操作失败', 'error');
    }
}
window.hermesDutyControl = hermesDutyControl;

async function hermesLineageLookup(ev) {
    if (ev) {
        ev.preventDefault();
        ev.stopPropagation();
    }
    const btn = ev?.currentTarget;
    const trace = btn?.getAttribute('data-hermes-trace') || '';
    if (!trace) return;
    const host = btn.closest('details')?.querySelector('[data-hermes-lineage]');
    if (host) {
        host.style.display = 'block';
        host.textContent = '查询链路…';
    }
    try {
        const res = await api('hermes_lineage_query', { query: trace });
        if (!host) return;
        if (!res?.success) {
            host.textContent = res?.error || '查询失败';
            return;
        }
        const links = res.links || [];
        if (!links.length) {
            host.textContent = `trace ${trace} 暂无其它落点`;
            return;
        }
        safeSetHTML(host, links.slice(0, 12).map(link => {
            const label = link.kind || 'link'
            const id = link.run_id || link.topic_id || link.id || link.action || ''
            const extra = link.stage || link.verdict || link.last_run_at || ''
            return `<div>${escapeHtml(label)} · ${escapeHtml(String(id))} ${escapeHtml(String(extra))}</div>`
        }).join(''));
    } catch (e) {
        if (host) host.textContent = e.message || '查询失败';
    }
}
window.hermesLineageLookup = hermesLineageLookup;

function renderCockpitData(status) {
    if (!status) return;

    // 0. 编排阶段徽标 + 同步后端流水
    try {
        const orch = status.orchestrator || {};
        const runtime = status.orchestration || {};
        const stageEl = document.getElementById('bizOrchStage');
        if (stageEl) {
            const label = orch.stage_label || runtime.stage_label || orch.detail || runtime.detail || '—';
            const running = !!runtime.running || String(orch.state || '') === 'running';
            stageEl.textContent = (running ? '● 运行中 · ' : '○ ') + String(label).slice(0, 48);
            stageEl.style.color = running ? '#34d399' : 'var(--dim)';
        }
        syncOpsLogsFromStatus(status);
    } catch (e) { /* ignore */ }

    // 🚨 串行总控离线警示横幅展示控制
    const offlineBanner = document.getElementById("dailyOpsSerialOfflineBanner");
    if (offlineBanner) {
        offlineBanner.style.display = status.serial_scheduler_offline ? "flex" : "none";
    }

    // 1. Monetization (变现看板)
    const mon = status.monetization || {};
    const totalRevEl = document.getElementById("bizTotalRevenue");
    if (totalRevEl) totalRevEl.textContent = mon.total_revenue || 0;
    const pacingEl = document.getElementById("bizMonthlyPacingBadge");
    if (pacingEl) {
        const cur = Number(mon.current_revenue || 0);
        const tgt = Number(mon.monthly_target || 20000);
        const pct = Number(mon.progress_pct || 0);
        pacingEl.textContent = `月入2万进度: ¥${cur.toLocaleString()} / ¥${tgt.toLocaleString()} (${pct}%) · 日标 ¥${Math.round(mon.daily_target || 667)}`;
    }
    const leadsEl = document.getElementById("bizLeads");
    if (leadsEl) safeSetHTML(leadsEl, `${mon.leads_count || 0}<span style="font-size:12px; font-weight:normal; color:var(--dim); margin-left:4px">人</span>`);
    const ordersEl = document.getElementById("bizOrders");
    if (ordersEl) safeSetHTML(ordersEl, `${mon.orders_count || 0}<span style="font-size:12px; font-weight:normal; color:var(--dim); margin-left:4px">笔</span>`);
    const infoFeeEl = document.getElementById("bizInfoFee");
    if (infoFeeEl) infoFeeEl.textContent = `￥${mon.info_fee_revenue || 0}`;
    const membershipEl = document.getElementById("bizMembership");
    if (membershipEl) membershipEl.textContent = `￥${mon.membership_revenue || 0}`;

    // 2. Core Assets (核心资产)
    const assets = status.core_assets || {};
    const newResEl = document.getElementById("bizNewResources");
    if (newResEl) newResEl.textContent = assets.new_resources_today || 0;
    const listedResEl = document.getElementById("bizListedResources");
    if (listedResEl) listedResEl.textContent = assets.total_listed_resources || 0;
    const assetsStatusEl = document.getElementById("bizAssetsStatus");
    if (assetsStatusEl) {
        if (assets.source_status === "healthy") {
            assetsStatusEl.textContent = assets.updated_at ? `同步正常 · ${assets.updated_at}` : "同步正常";
            assetsStatusEl.style.color = "var(--dim)";
        } else {
            assetsStatusEl.textContent = `⚠️ 同步异常：${(assets.error || "状态未知").slice(0, 40)}`;
            assetsStatusEl.style.color = "#fbbf24";
        }
    }

    // 3. Traffic Pool (短视频矩阵专属大盘，若当前页签存在相关容器则安全更新，否则跳过)
    const quota = status.quota || {};
    const plannedTotal = Number(quota.total || 0);
    const planLabel = document.getElementById('bizVideoPlanLabel');
    if (planLabel) planLabel.textContent = `今日短视频生产进度 · 计划 ${plannedTotal || 0} 条`;
    const publishedCount = Number(quota.published || 0);
    const detail = quota.published_detail || {};
    // 判定"从未触发过编排且今天也没发过片"：三条视频全"待生成" + 无真实发布
    const neverTriggered = (
        (!status.orchestrator || !status.orchestrator.state || status.orchestrator.state === 'idle')
        && (!status.orchestration || !status.orchestration.running)
        && (!quota.v1 || quota.v1 === '待生成')
        && (!quota.v2 || quota.v2 === '待生成')
        && (!quota.v3 || quota.v3 === '待生成')
        && publishedCount <= 0
    );
    const progressEl = document.getElementById("bizVideoProgress");
    if (progressEl) {
        // 来源明细文案：浏览器直发 X · 矩阵 Y（有值才拼）
        const srcParts = [];
        if (detail.browser) srcParts.push(`直发${detail.browser}`);
        if (detail.matrix) srcParts.push(`矩阵${detail.matrix}`);
        const srcHint = srcParts.length ? `（${srcParts.join(' · ')}）` : '';
        if (neverTriggered) {
            progressEl.textContent = `未触发 · 计划 ${plannedTotal || 0} 条`;
            progressEl.style.color = 'var(--dim)';
            progressEl.title = '尚未触发过今日编排，今天也没有检测到发布成功记录';
        } else {
            progressEl.textContent = `今日已发布：${publishedCount}/${plannedTotal || 0}${srcHint}`;
            progressEl.style.color = publishedCount > 0 ? '#10b981' : '';
            progressEl.title = publishedCount > 0
                ? `真实发布统计（当日全部来源，去重）：浏览器直发 ${detail.browser || 0} + 矩阵 ${detail.matrix || 0}`
                : '今日编排进行中，暂无发布成功记录';
        }
    }

    const renderVideoSlot = (elId, state) => {
        const el = document.getElementById(elId);
        if (!el) return;
        if (neverTriggered) {
            el.textContent = '⚪ 未触发';
            el.style.color = 'var(--dim)';
            el.title = '尚未触发过今日编排，点击顶部「⚡ 立即触发今日编排」启动';
        } else if ((!state || state === '待生成') && publishedCount > 0) {
            // 有真实发布但编排槽位没写状态（如你直接在矩阵/手机端发的）
            el.textContent = '✅ 已发布(外部)';
            el.style.color = '#10b981';
            el.title = '检测到当日发布成功记录，但未走驾驶舱编排链路（来自矩阵发布/浏览器直发）';
        } else {
            el.textContent = state || '待生成';
            el.style.color = getQuotaColor(state);
            el.title = '';
        }
    };
    renderVideoSlot('bizVideo1', quota.v1);
    renderVideoSlot('bizVideo2', quota.v2);
    renderVideoSlot('bizVideo3', quota.v3);

    const accounts = status.accounts || [];
    const accContainer = document.getElementById("bizAccountsContainer");
    if (accContainer) {
        if (accounts.length) {
            // 需求2：账号左右对称——左栏抖音、右栏视频号
            // 平台判定不只看 platform 字段（旧后端可能不下发），还从 key/name/account_id 里嗅探关键词，
            // 避免后端未补 platform 时全部落到同一栏。
            const normPlat = (acc) => {
                const cand = [
                    acc && acc.platform,
                    acc && acc.key,
                    acc && acc.name,
                    acc && acc.account_key,
                    acc && acc.account_id,
                    acc && acc.account_name,
                    // 兜底：把整个对象序列化再嗅探一次，防止字段名对不上
                    (() => { try { return JSON.stringify(acc || {}); } catch (e) { return ''; } })(),
                ].map(x => String(x || '').toLowerCase()).join(' ');
                if (/douyin|抖音|tiktok|(^|[^a-z])dy([^a-z]|$)/.test(cand)) return 'douyin';
                if (/wechat|视频号|微信|channels|(^|[^a-z])wx([^a-z]|$)/.test(cand)) return 'wechat';
                return 'unknown';
            };
            // 调试：把无法识别的账号原始对象打到 console，方便看真实字段
            try {
                const _dbg = accounts.filter(a => normPlat(a) === 'unknown');
                if (_dbg.length) {
                    console.warn('[Cockpit] 平台未识别账号原始数据：', _dbg);
                }
            } catch (e) { /* ignore */ }
            const douyinAccs = accounts.filter(a => normPlat(a) === 'douyin');
            const wechatAccs = accounts.filter(a => normPlat(a) === 'wechat');
            const otherAccs = accounts.filter(a => normPlat(a) === 'unknown');

            const accChip = (acc) => {
                const ok = acc.state === '正常';
                const color = ok ? '#10b981' : (acc.state === '预警' ? '#fbbf24' : '#ef4444');
                const slotTxt = acc.slot ? `<span style="color:var(--dim); font-size:11px"> #${escapeHtml(String(acc.slot))}</span>` : '';
                return `
                    <div style="padding:5px 8px; background:rgba(255,255,255,0.05); border-radius:5px; font-size:12px; border-left:2px solid ${color}">
                        ${escapeHtml(acc.name)}${slotTxt}
                        <span style="color:${color}; margin-left:4px">${escapeHtml(acc.state)}</span>
                    </div>`;
            };
            const colHtml = (label, list) => `
                <div style="display:flex; flex-direction:column; gap:6px">
                    <div style="font-size:11px; color:var(--dim); font-weight:600; text-align:center; padding-bottom:2px; border-bottom:1px dashed var(--border)">${label}</div>
                    ${list.length ? list.map(accChip).join('') : '<div style="font-size:11px; color:var(--dim); text-align:center; padding:6px">无账号</div>'}
                </div>`;
            accContainer.style.display = 'grid';
            accContainer.style.gridTemplateColumns = '1fr 1fr';
            let html = colHtml('📱 抖音', douyinAccs) + colHtml('🎬 视频号', wechatAccs);
            // 平台无法判定的账号：显式列一行，避免"6个号全塞抖音"式的错分
            if (otherAccs.length) {
                const unknownChips = otherAccs.map(a => escapeHtml(a.name || a.key || '?')).join('、');
                html += `<div style="grid-column:1 / -1; margin-top:6px; padding:6px 8px; background:rgba(251,191,36,0.08); border:1px dashed rgba(251,191,36,0.4); border-radius:5px; font-size:11px; color:#fbbf24">
                    ⚠️ 平台未识别（${otherAccs.length}）：${unknownChips}
                    <span style="color:var(--dim); margin-left:6px">采集数据里没写清 platform，请重新触发一次采集或检查账号命名</span>
                </div>`;
            }
            safeSetHTML(accContainer, html);
        } else {
            // A: 数据未接入时不再是苍白"暂无接入账号"，明确指出根因 + 引导到采集入口
            accContainer.style.display = 'block';
            safeSetHTML(accContainer, `
                <div style="width:100%; padding:10px 12px; background:rgba(251,191,36,0.08); border:1px solid rgba(251,191,36,0.35); border-radius:6px; font-size:12px; color:#fbbf24; display:flex; flex-direction:column; gap:6px">
                    <div style="font-weight:600">⚠️ 未同步过账号数据</div>
                    <div style="color:var(--dim); line-height:1.5">
                        本卡片读取 <code style="font-size:11px">creator/output/data/*_latest.json</code>；
                        请先到「📹 短视频运营助手」触发一次采集，此处才会出账号健康 chip。
                    </div>
                    <button type="button" onclick="jumpToCreatorTab()"
                        style="align-self:flex-start; padding:4px 10px; font-size:12px; border-radius:6px
                               border:1px solid rgba(251,191,36,0.5); background:rgba(251,191,36,0.15)
                               color:#fbbf24; cursor:pointer">
                        → 前往账号采集
                    </button>
                </div>`);
        }
    }

    // 需求2：今日发布明细——账号 → 具体视频 对应关系
    const pubDetailEl = document.getElementById("bizPublishDetailContainer");
    if (pubDetailEl) {
        const pubItems = quota.published_items || [];
        const platLabel = (p) => (p === 'douyin' ? '抖音' : (p === 'wechat' ? '视频号' : (p || '未知')));
        const srcLabel = (s) => (s === 'browser' ? '直发' : (s === 'matrix' ? '矩阵' : s || ''));
        const accountPlatform = (acc) => {
            const direct = String(acc?.platform || '').toLowerCase();
            if (direct === 'douyin' || direct === '抖音') return 'douyin';
            if (['wechat', 'channels', '视频号', '微信视频号'].includes(direct)) return 'wechat';
            const key = String(acc?.key || '');
            return key.startsWith('douyin_') ? 'douyin' : (key.startsWith('wechat_') ? 'wechat' : 'unknown');
        };
        const itemKey = (it) => `${String(it?.platform || '')}_${String(it?.slot || '')}`;
        const itemsByAccount = new Map();
        pubItems.forEach(it => {
            const key = itemKey(it);
            if (!itemsByAccount.has(key)) itemsByAccount.set(key, []);
            itemsByAccount.get(key).push(it);
        });
        // 固定展示六个账号；当天没发的号也明确显示“今日未发布”，避免只列成功项造成误解。
        const accountRows = accounts
            .map(acc => ({
                ...acc,
                _platform: accountPlatform(acc),
                _slot: String(acc.slot || acc.account_id || '').trim(),
            }))
            .filter(acc => acc._platform !== 'unknown' && acc._slot)
            .sort((a, b) => `${a._platform}_${a._slot}`.localeCompare(`${b._platform}_${b._slot}`));
        if (accountRows.length) {
            safeSetHTML(pubDetailEl, accountRows.map(acc => {
                const matched = itemsByAccount.get(`${acc._platform}_${acc._slot}`) || []
                const acct = `${platLabel(acc._platform)} #${escapeHtml(acc._slot)} · ${escapeHtml(acc.name || '')}`
                if (!matched.length) {
                    return `
                        <div style="display:flex; align-items:center; gap:8px; padding:6px 8px; background:rgba(148,163,184,0.05); border-radius:5px; border-left:2px solid #64748b">
                            <span style="flex-shrink:0; font-weight:600; color:#94a3b8">${acct}</span>
                            <span style="color:var(--dim)">→</span>
                            <span style="color:var(--dim)">今日未发布</span>
                        </div>`
                }
                return matched.map(it => {
                const t = escapeHtml(it.title || '(无标题)')
                const time = it.ts ? escapeHtml(String(it.ts).slice(11, 16)) : ''
                return `
                    <div style="display:flex; align-items:center; gap:8px; padding:6px 8px; background:rgba(16,185,129,0.06); border-radius:5px; border-left:2px solid #10b981">
                        <span style="flex-shrink:0; font-weight:600; color:#34d399">${acct}</span>
                        <span style="color:var(--dim)">→</span>
                        <span style="flex:1; overflow:hidden; text-overflow:ellipsis; white-space:nowrap" title="${t}">${t}</span>
                        <span style="flex-shrink:0; font-size:10px; color:var(--dim)">${srcLabel(it.source)}${time ? ' · ' + time : ''}</span>
                    </div>`
                }).join('')
            }).join(""));
        } else if (pubItems.length) {
            // 账号健康数据异常时仍保留真实发布流水，不因账号卡片失败而隐藏视频。
            safeSetHTML(pubDetailEl, pubItems.map(it => {
                const acct = `${platLabel(it.platform)}${it.slot ? ' #' + escapeHtml(String(it.slot)) : ''}`
                const t = escapeHtml(it.title || '(无标题)')
                const time = it.ts ? escapeHtml(String(it.ts).slice(11, 16)) : ''
                return `<div style="padding:6px 8px; background:rgba(16,185,129,0.06); border-radius:5px; border-left:2px solid #10b981">
                    <b style="color:#34d399">${acct}</b> → ${t}
                    <span style="float:right; font-size:10px; color:var(--dim)">${srcLabel(it.source)}${time ? ' · ' + time : ''}</span>
                </div>`
            }).join(''));
        } else {
            safeSetHTML(pubDetailEl, `<div style="font-size:11px; color:var(--dim); padding:6px 2px">今日暂无发布成功记录</div>`);
        }
    }

    // 4. Action Items：同类合并、紧急优先、可处理/可关闭。
    const dismissedIds = new Set(JSON.parse(localStorage.getItem('daily_ops_dismissed_alerts') || '[]'));
    const items = (status.action_items || []).filter(item => !dismissedIds.has(String(item.id || '')));
    const itemsContainer = document.getElementById("bizActionItemsContainer");
    const actionableCount = items.filter(item => item.severity !== 'info').length;
    const actionCountEl = document.getElementById("bizActionCount");
    if (actionCountEl) actionCountEl.textContent = actionableCount ? `${actionableCount} 项待处理` : '全部正常';

    if (!itemsContainer) return;
    if (!items.length) {
        safeSetHTML(itemsContainer, `<div style="padding:20px; text-align:center; color:#34d399">✅ 当前没有待处理事项</div>`);
    } else {
        safeSetHTML(itemsContainer, items.map(alert => {
            const critical = alert.severity === 'critical'
            const info = alert.severity === 'info'
            const color = critical ? '#ef4444' : (info ? '#10b981' : '#f59e0b')
            const label = critical ? '紧急' : (info ? '正常' : '提醒')
            const countBadge = Number(alert.count || 1) > 1
                ? `<span style="font-size:10px; color:#fbbf24; background:rgba(251,191,36,.12); padding:2px 6px; border-radius:10px">重复 ${Number(alert.count)} 次，已合并</span>`
                : ''
            const payload = encodeURIComponent(JSON.stringify({
                id: alert.id || '',
                alert_ids: alert.alert_ids || [],
                target_tab: alert.target_tab || '',
                target_kind: alert.target_kind || '',
                target_id: alert.target_id || '',
                target_index: alert.target_index,
                account_name: alert.account_name || '',
                video_title: alert.video_title || '',
                action_label: alert.action_label || '',
                autoheal_action: alert.autoheal_action || '',
            }))
            return `
        <div class="daily-action-card" data-daily-alert-id="${escapeHtml(String(alert.id || ''))}" style="display:flex; flex-direction:column; gap:8px; padding:11px; background:rgba(255,255,255,0.025); border:1px solid ${color}33; border-left:3px solid ${color}; border-radius:8px; transition:all .2s ease">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px">
                <div style="display:flex; align-items:center; gap:6px; min-width:0">
                    <span style="font-weight:700; color:${color}">${critical ? '🔴' : (info ? '🟢' : '🟠')} ${label}</span>
                    <span style="font-weight:650; color:var(--text); overflow:hidden; text-overflow:ellipsis; white-space:nowrap">${escapeHtml(alert.title || '待办事项')}</span>
                </div>
                <span style="font-size:11px; color:var(--dim); flex-shrink:0">${escapeHtml(alert.time)}</span>
            </div>
            <div style="color:var(--dim); line-height:1.5">${escapeHtml(alert.message)}</div>
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px">
                <div>${countBadge}</div>
                ${info ? '' : `<div style="display:flex; gap:7px">
                    ${alert.target_tab ? `<button type="button" onclick="handleDailyActionItem('${payload}', false)" style="padding:5px 10px; border-radius:6px; border:1px solid ${color}66; background:${color}18; color:${color}; cursor:pointer">${escapeHtml(alert.action_label || '立即处理')}</button>` : ''}
                    <button type="button" onclick="handleDailyActionItem('${payload}', true)" style="padding:5px 10px; border-radius:6px; border:1px solid rgba(148,163,184,.28); background:transparent; color:#94a3b8; cursor:pointer">标为已办</button>
                </div>`}
            </div>
        </div>`
        }).join(""));
    }
}

async function handleDailyActionItem(encodedPayload, dismiss) {
    let item = {};
    try {
        item = JSON.parse(decodeURIComponent(encodedPayload || ''));
    } catch (e) {
        showToast('待办数据解析失败', 'error');
        return;
    }
    if (!dismiss) {
        // 2026-12-11 h-2f4af7df：带自愈接口的卡片，先真调接口再切页签。
        // 原来这里只切页签就 return，卡片写着「立即自愈复位」却什么也没做。
        if (item.autoheal_action) {
            await runDailyAutoheal(item);
            return;
        }
        if (typeof applyStudioFocus === 'function') {
            applyStudioFocus(item);
        } else if (item.target_tab && typeof switchTab === 'function') {
            switchTab(item.target_tab);
        }
        return;
    }
    try {
        if (Array.isArray(item.alert_ids) && item.alert_ids.length) {
            const res = await api('handle_hermes_alert', {
                alert_ids: item.alert_ids,
                alert_action: 'resolve',
            });
            if (!res?.success) throw new Error(res?.error || '关闭失败');
        } else {
            const dismissed = new Set(JSON.parse(localStorage.getItem('daily_ops_dismissed_alerts') || '[]'));
            dismissed.add(String(item.id || ''));
            localStorage.setItem('daily_ops_dismissed_alerts', JSON.stringify([...dismissed].slice(-100)));
        }
        showToast('待办已关闭', 'success');
        await loadDailyOpsData(true);
    } catch (e) {
        showToast('关闭失败：' + e.message, 'error');
    }
}

// 2026-12-11 h-2f4af7df：真调自愈接口，把动作明细回显到卡片上。
// 自愈逻辑只读 config 判断要不要拉起，不会擅自改 enabled（单子验收第 1 条要求）。
async function runDailyAutoheal(item) {
    const label = item.action_label || '立即自愈';
    showToast(label + '执行中…', 'info');
    let res = null;
    try {
        res = await api(item.autoheal_action, {});
    } catch (e) {
        window._dailyAutohealResult = {id: String(item.id || ''), ok: false,
            detail: '请求失败：' + (e && e.message ? e.message : e)};
        showDailyAutohealResult(item, false, window._dailyAutohealResult.detail);
        return;
    }
    if (!res || res.success === false) {
        window._dailyAutohealResult = {id: String(item.id || ''), ok: false,
            detail: (res && (res.error || res.message)) || '自愈接口返回失败'};
        showDailyAutohealResult(item, false, window._dailyAutohealResult.detail);
        return;
    }
    const actions = Array.isArray(res.actions) ? res.actions
        : Array.isArray(res.healed) ? res.healed
        : (res.detail || res.message) ? [String(res.detail || res.message)]
        : [];
    const detail = actions.length ? actions.join('；') : '自愈完成，无额外动作';
    // 先把结果存到全局，卡片重载后还能重新挂回去，避免明细被刷新冲掉。
    window._dailyAutohealResult = {id: String(item.id || ''), ok: true, detail};
    showDailyAutohealResult(item, true, detail);
    if (item.target_tab && typeof switchTab === 'function') {
        switchTab(item.target_tab);
    }
    await loadDailyOpsData(true);
    // 重载后把结果重新写回卡片
    showDailyAutohealResult(window._dailyAutohealResult, true, detail);
}

// 把自愈结果写回卡片：成功绿色、失败红色，带动作明细。
function showDailyAutohealResult(item, ok, detail) {
    const color = ok ? '#10b981' : '#ef4444';
    const head = ok ? '✅ 自愈完成' : '❌ 自愈失败';
    const html = `<div style="margin-top:8px; padding:8px 10px; border-radius:6px; border:1px solid ${color}55; background:${color}14; color:${color}; font-size:12px; line-height:1.6; white-space:pre-wrap">${escapeHtml(head)}：${escapeHtml(String(detail || ''))}</div>`;
    const nodes = document.querySelectorAll('[data-daily-alert-id]');
    let placed = false;
    nodes.forEach((node) => {
        if (placed) return;
        if (node.getAttribute('data-daily-alert-id') === String(item.id || '')) {
            const old = node.querySelector('.daily-autoheal-result');
            if (old) old.remove();
            const box = document.createElement('div');
            box.className = 'daily-autoheal-result';
            box.innerHTML = html;
            node.appendChild(box);
            placed = true;
        }
    });
    showToast(ok ? '自愈完成：' + detail : '自愈失败：' + detail, ok ? 'success' : 'error');
}

function getQuotaColor(state) {
    if (!state) return 'var(--dim)';
    const s = String(state);
    if (s.includes('已完成') || s.includes('已发布') || s.includes('合成完成') || s.includes('成功') || s === '100%') return '#10b981';
    if (
        s.includes('生成中') || s.includes('进行中') || s.includes('已下单') ||
        s.includes('排队') || s.includes('合成中') || s.includes('渲染')
    ) return '#3b82f6';
    if (s.includes('失败') || s.includes('异常') || s.includes('中断') || s.includes('终止') || s.includes('取消')) return 'var(--warn)';
    return 'var(--dim)';
}

/** 本地追加一条流水（立即反馈；真实阶段以后端 status.logs 为准） */
function appendOpsLog(msg, level) {
    const logBox = document.getElementById("opsEventLogStream");
    if (!logBox) return;
    let color = '#cbd5e1';
    const lv = String(level || '').toUpperCase();
    if (lv === 'ERROR' || String(msg).includes('[ERROR]')) color = '#f87171';
    else if (lv === 'WARN' || String(msg).includes('[WARN]')) color = '#fbbf24';
    else if (lv === 'SUCCESS' || String(msg).includes('[SUCCESS]') || String(msg).includes('[INFO] [混剪')) color = '#34d399';
    const div = document.createElement('div');
    div.style.color = color;
    div.style.lineHeight = '1.45';
    div.style.wordBreak = 'break-word';
    // msg 可能含后端纯文本；禁止裸 HTML 注入
    div.textContent = msg;
    logBox.appendChild(div);
    logBox.scrollTop = logBox.scrollHeight;
}

/** 用后端 status.logs 全量同步流水（去重追加）。
 *  clearOpsLogs 后 window._opsLogClearBaseline 记录后端已产生的 logs 长度，
 *  只追加基线之后的新行，避免"清除显示"被下轮询立刻回灌旧日志。
 */
function syncOpsLogsFromStatus(status) {
    const logBox = document.getElementById("opsEventLogStream");
    if (!logBox) return;
    const logs = (status && Array.isArray(status.logs)) ? status.logs : [];
    if (!logs.length) return;
    const prev = window._opsLogSynced || [];
    const baseline = window._opsLogClearBaseline || 0;
    // 找新增后缀
    let start = 0;
    if (prev.length && logs.length >= prev.length) {
        // 简单对齐：若 prev 是 logs 的前缀则只追加新行
        let isPrefix = true;
        for (let i = 0; i < prev.length; i++) {
            if (prev[i] !== logs[i]) { isPrefix = false; break; }
        }
        start = isPrefix ? prev.length : 0;
        if (!isPrefix) {
            // 强制重开等场景：整表替换
            logBox.innerHTML = '';
            start = 0;
            window._opsLogClearBaseline = 0;
        }
    } else if (prev.length && logs.length < prev.length) {
        logBox.innerHTML = '';
        start = 0;
        window._opsLogClearBaseline = 0;
    }
    // 应用清屏基线：只从 baseline 之后开始追加
    if (start < baseline) start = baseline;
    for (let i = start; i < logs.length; i++) {
        const line = String(logs[i] || '');
        let level = 'INFO';
        if (line.includes('[ERROR]')) level = 'ERROR';
        else if (line.includes('[WARN]')) level = 'WARN';
        else if (line.includes('[SUCCESS]')) level = 'SUCCESS';
        appendOpsLog(line, level);
    }
    window._opsLogSynced = logs.slice();
}

/** 编排进行中轮询后端流水（5s；空闲阶段 12s）。 */
function startOpsLogPolling() {
    if (window._opsLogPollTimer) {
        clearInterval(window._opsLogPollTimer);
        window._opsLogPollTimer = null;
    }
    let idleTicks = 0;
    const tick = async () => {
        try {
            const res = await api('daily_ops_status', { force: true });
            if (!(res && res.success)) return;
            const st = res.status || {};
            renderCockpitData(st);
            syncOpsLogsFromStatus(st);
            const orch = st.orchestrator || {};
            const runtime = st.orchestration || {};
            const state = String(orch.state || '').toLowerCase();
            const running = !!runtime.running || state === 'running';
            if (!running && ['completed', 'failed', 'stopped', 'idle'].includes(state)) {
                idleTicks += 1;
                if (idleTicks >= 2) {
                    clearInterval(window._opsLogPollTimer);
                    window._opsLogPollTimer = null;
                }
            } else {
                idleTicks = 0;
            }
        } catch (e) {
            console.warn('[Cockpit] log poll failed', e);
        }
    };
    // 编排运行中每 5s 拉一次；驾驶舱 status 构建 ~1.5s，5s 已经足够拿实时阶段。
    window._opsLogPollTimer = setInterval(tick, 5000);
}

function stopOpsLogPolling() {
    if (window._opsLogPollTimer) {
        clearInterval(window._opsLogPollTimer);
        window._opsLogPollTimer = null;
    }
}

/**
 * 触发今日编排。
 * - 若后端返回 already_running：弹窗确认
 *   · 取消 = 不打断，继续等待当前编排
 *   · 确定 = force_restart 彻底终止后重开
 */
async function triggerDailyOpsOrchestration() {
    const btn = (typeof event !== 'undefined' && event && event.currentTarget)
        ? event.currentTarget
        : document.querySelector('button[onclick*="triggerDailyOpsOrchestration"]');
    const originalText = btn ? btn.innerHTML : '';
    if (btn) {
        safeSetHTML(btn, "⚡ 提交编排…");
        btn.disabled = true;
        btn.style.opacity = "0.7";
    }

    try {
        const pathCfg = collectDailyPathConfigFromUI();
        // “立即触发今日编排”始终自动确认AI素材并直接合成
        pathCfg.require_ai_media_confirmation = false;
        appendOpsLog(`[SYSTEM] 请求启动今日编排 · 真实 ${pathCfg.real_count} + AI ${pathCfg.ai_count}`, 'INFO');
        const _p = window._dailyPathPlan || {};
        const _img = _p.ai_image_count ?? 3, _vid = _p.ai_video_count ?? 2;
        const _res = _p.ai_video_resolution || '720p', _dur = _p.ai_video_duration ?? 6;
        appendOpsLog(
            `[PATH] 真实封面/片尾=${pathCfg.real_cover.cover_type}/${pathCfg.real_cover.ending_type}；` +
            `AI封面/片尾=${pathCfg.ai_cover.cover_type}/${pathCfg.ai_cover.ending_type}；` +
            `每条 AI：${_img}图+${_vid}视频(${_res}/${_dur}s)；素材全局去重`,
            'INFO'
        );

        const payload = { ...pathCfg, save_path_config: true };
        let res = await api('trigger_daily_ops', payload);

        // 正在执行 → 二次确认
        if (res && (res.already_running || res.error_code === 'ORCHESTRATION_RUNNING')) {
            const rt = res.runtime || {};
            const stage = rt.stage_label || rt.stage || '执行中';
            const detail = rt.detail || res.message || '';
            const started = rt.started_at ? `\n开始时间：${rt.started_at}` : '';
            const ok = await window.confirm(
                `今日编排正在执行中，不能叠跑。\n\n` +
                `当前阶段：${stage}\n` +
                `${detail ? `详情：${detail}\n` : ''}` +
                `${started}\n\n` +
                `【取消】= 不打断，等待当前编排完成\n` +
                `【确定】= 彻底终止当前任务，并重新开始今日编排`
            );
            if (!ok) {
                appendOpsLog('[WAIT] 已取消重复启动，继续等待当前编排完成。流水将自动刷新。', 'WARN');
                showToast('已取消：等待当前编排完成', 'info');
                startOpsLogPolling();
                return;
            }
            appendOpsLog('[SYSTEM] 用户确认强制重开：正在终止当前编排…', 'WARN');
            res = await api('trigger_daily_ops', { ...payload, force_restart: true });
        }

        if (res && res.success) {
            const plan = (res.run && res.run.daily_plan) || {};
            const total = plan.total || (pathCfg.real_count + pathCfg.ai_count);
            const gen = res.generation || res.run?.generation || '';
            appendOpsLog(
                `[SUCCESS] 编排已受理${gen ? ' gen=' + gen : ''}（合计 ${total} 条）` +
                (res.force_restart ? ' · 已强制重开' : ''),
                'SUCCESS'
            );
            showToast(res.message || '今日编排已启动', 'success');
            // 立刻拉一次状态 + 持续轮询真实流水
            setTimeout(() => loadDailyOpsData(true), 400);
            startOpsLogPolling();
        } else {
            appendOpsLog(`[ERROR] 编排失败: ${res?.error || res?.message || '未知'}`, 'ERROR');
            showToast('触发失败: ' + (res?.error || res?.message || '未知'), 'error');
        }
    } catch (e) {
        appendOpsLog(`[ERROR] 请求异常: ${e.message}`, 'ERROR');
        showToast('请求异常: ' + e.message, 'error');
    } finally {
        if (btn) {
            safeSetHTML(btn, originalText || '⚡ 立即触发今日编排');
            btn.disabled = false;
            btn.style.opacity = '1';
        }
    }
}

function clearOpsLogs() {
    const logBox = document.getElementById("opsEventLogStream");
    if (logBox) {
        logBox.innerHTML = '';
        appendOpsLog('[SYSTEM] 屏幕已清理。等待新事件…', 'INFO');
    }
    // 记录基线：下一次轮询同步时，只追加基线之后的新日志，避免旧行回灌
    window._opsLogClearBaseline = (window._opsLogSynced || []).length;
}

/**
 * 直接终止当前今日编排（含 AI 出图/出视频/混剪下单前的后续步骤）。
 * 说明：若正卡在豆包 HTTP 等待中，需等本次请求返回后才会在检查点退出；
 * 若仍卡住，可再点一次或刷新后重试。
 *
 * 若后端返回 thread_still_alive=true，前端会启动"退出观察"轮询（每 4s 轮询
 * daily_ops_status 直到 orchestration.running=false 或达到上限），期间按钮保持
 * "🛑 终止中…"，避免用户误以为按钮无响应。
 */
async function stopDailyOpsOrchestration() {
    const ok = await window.confirm(
        '确认终止当前今日编排？\n\n' +
        '将停止：口播审证 / AI 图片生成 / AI 视频生成 / 后续混剪下单。\n' +
        '不会自动重开新任务。\n\n' +
        '注意：若正在等待豆包接口返回，会在本段请求结束后立刻退出，不会再开下一段图/视频。'
    );
    if (!ok) return;

    const btn = document.getElementById('btnStopDailyOps');
    const original = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        safeSetHTML(btn, '🛑 终止中…');
    }
    appendOpsLog('[SYSTEM] 正在发送终止指令…', 'WARN');
    try {
        const res = await api('daily_video_workflow_stop', {});
        if (res && res.success) {
            appendOpsLog(`[SUCCESS] ${res.message || '编排已终止'}`, 'SUCCESS');
            const threadAlive = !!(res.stop && res.stop.thread_still_alive);
            if (threadAlive) {
                appendOpsLog('[WARN] 后台仍在等待外部 API；已进入退出观察，返回后自动结束。', 'WARN');
                safeSetHTML(btn, '🛑 等待后台退出…');
                // 观察：最多 60 次（约 4 分钟）
                let ticks = 0;
                const observer = setInterval(async () => {
                    ticks += 1;
                    try {
                        const s = await api('daily_ops_status', { force: true });
                        if (s && s.success) {
                            const st = s.status || {};
                            renderCockpitData(st);
                            syncOpsLogsFromStatus(st);
                            const runtime = st.orchestration || {};
                            if (!runtime.running) {
                                clearInterval(observer);
                                appendOpsLog('[SUCCESS] 后台线程已退出，锁已释放。', 'SUCCESS');
                                if (btn) {
                                    btn.disabled = false;
                                    safeSetHTML(btn, original || '🛑 终止图/视频生成');
                                }
                            }
                        }
                    } catch (e) { /* 静默 */ }
                    if (ticks >= 60) {
                        clearInterval(observer);
                        appendOpsLog('[WARN] 退出观察超时（4min），请手动刷新数据或重启服务。', 'WARN');
                        if (btn) {
                            btn.disabled = false;
                            safeSetHTML(btn, original || '🛑 终止图/视频生成');
                        }
                    }
                }, 4000);
                showToast(res.message || '已发送终止，等待后台退出', 'info');
                stopOpsLogPolling();
                return;
            }
            showToast(res.message || '已终止', 'success');
            stopOpsLogPolling();
            setTimeout(() => loadDailyOpsData(true), 500);
        } else {
            appendOpsLog(`[ERROR] 终止失败: ${res?.error || '未知'}`, 'ERROR');
            showToast('终止失败: ' + (res?.error || '未知'), 'error');
        }
    } catch (e) {
        appendOpsLog(`[ERROR] 终止异常: ${e.message}`, 'ERROR');
        showToast('终止异常: ' + e.message, 'error');
    } finally {
        // thread_still_alive 分支已 return，走到这里的都是同步结束场景
        if (btn && btn.disabled && !btn.innerHTML.includes('等待后台退出')) {
            btn.disabled = false;
            safeSetHTML(btn, original || '🛑 终止图/视频生成');
        }
    }
}

window.destroyDailyOpsTab = function() {
    try { if (typeof _hermesDutyTimer !== 'undefined' && _hermesDutyTimer) { clearInterval(_hermesDutyTimer); clearTimeout(_hermesDutyTimer); _hermesDutyTimer = null; } } catch(e) {}
    try { if (typeof window._hermesDutyTimer !== 'undefined' && window._hermesDutyTimer) { clearInterval(window._hermesDutyTimer); clearTimeout(window._hermesDutyTimer); window._hermesDutyTimer = null; } } catch(e) {}
    try { if (typeof _opsLogPollTimer !== 'undefined' && _opsLogPollTimer) { clearInterval(_opsLogPollTimer); clearTimeout(_opsLogPollTimer); _opsLogPollTimer = null; } } catch(e) {}
    try { if (typeof window._opsLogPollTimer !== 'undefined' && window._opsLogPollTimer) { clearInterval(window._opsLogPollTimer); clearTimeout(window._opsLogPollTimer); window._opsLogPollTimer = null; } } catch(e) {}
    try { if (typeof observer !== 'undefined' && observer) { clearInterval(observer); clearTimeout(observer); observer = null; } } catch(e) {}
    try { if (typeof window.observer !== 'undefined' && window.observer) { clearInterval(window.observer); clearTimeout(window.observer); window.observer = null; } } catch(e) {}
};


// ── 小芋决策卡（替换旧的写死搞钱行动卡） ────────
const xdcEsc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

async function loadXiaoyuDecisionCard() {
    const head = document.getElementById('xdcHeadline');
    const box = document.getElementById('xdcItems');
    if (!head || !box) return;
    const res = await api('xiaoyu_decision_card_today', {});
    if (!res || !res.success) {
        head.textContent = `决策卡读取失败：${res?.error || '未知错误'}`;
        return;
    }
    const dayEl = document.getElementById('xdcDay');
    if (dayEl) dayEl.textContent = res.day ? `${res.day}${res.is_today ? '' : '（今天的卡还没生成，显示最近一张）'}` : '（还没有卡）';
    head.textContent = res.headline || (res.day ? '卡片没有写结论' : '还没有生成过决策卡');

    // 今天卡上的事 + 日志里还开着的卡（去重）
    const items = [];
    const seen = new Set();
    for (const d of (res.decisions || [])) {
        items.push({ id: d.log_id, title: d.topic || '', detail: [d.ask, d.advice ? '建议：' + d.advice : '', d.why ? '理由：' + d.why : ''].filter(Boolean).join(' ｜ '), review: '' });
        if (d.log_id) seen.add(d.log_id);
    }
    for (const e of (res.open_entries || [])) {
        if (seen.has(e.id)) continue;
        items.push({ id: e.id, title: e.card_topic || e.decision, detail: e.decision || '', review: e.review || '', conclusion: e.conclusion || '' });
    }
    if (!items.length) {
        safeSetHTML(box, '<div style="font-size:12px; color:#047857">✅ 今天没有要拍板的事。</div>');
    } else {
        const today = new Date().toISOString().slice(0, 10);
        safeSetHTML(box, items.map(it => {
            const btns = it.id ? `
                <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center; margin-top:8px">
                    <input id="xdcNote_${xdcEsc(it.id)}" placeholder="补一句（放手必填）" style="flex:1; min-width:160px; font-size:12px; padding:4px 8px">
                    <input id="xdcDate_${xdcEsc(it.id)}" type="date" min="${today}" style="font-size:12px; padding:3px 6px">
                    <button type="button" class="btn btn-small" onclick="xiaoyuCardAct('${xdcEsc(it.id)}','拍板')" style="font-size:11px">✅ 拍板</button>
                    <button type="button" class="btn btn-secondary btn-small" onclick="xiaoyuCardAct('${xdcEsc(it.id)}','定期限')" style="font-size:11px">⏰ 定期限</button>
                    <button type="button" class="btn btn-secondary btn-small" onclick="xiaoyuCardAct('${xdcEsc(it.id)}','放手')" style="font-size:11px">🖐 放手</button>
                </div>` : '<div style="font-size:11px; color:var(--dim); margin-top:6px">（这件事还没进决策日志，等小芋下一轮生成卡时登记）</div>';
            return `<div style="padding:10px 12px; border-radius:10px; background:rgba(255,255,255,0.6); border:1px solid var(--border)">
                <div style="font-weight:700">${xdcEsc(it.title)}</div>
                ${it.detail && it.detail !== it.title ? `<div style="font-size:12px; color:var(--dim); margin-top:3px">${xdcEsc(it.detail)}</div>` : ''}
                ${it.review ? `<div style="font-size:11px; color:#b45309; margin-top:3px">复盘日：${xdcEsc(it.review)}${it.conclusion ? ' · ' + xdcEsc(it.conclusion) : ''}</div>` : ''}
                ${btns}
            </div>`;
        }).join(''));
    }

    const nt = res.not_today || [];
    const ntCount = document.getElementById('xdcNotTodayCount');
    if (ntCount) ntCount.textContent = nt.length;
    const ntBox = document.getElementById('xdcNotToday');
    if (ntBox) safeSetHTML(ntBox, nt.map(n => `<div>· <b>${xdcEsc(n.ref || n.topic || '')}</b> <span style="color:var(--dim)">${xdcEsc(n.why || '')}</span></div>`).join('') || '<div style="color:var(--dim)">无</div>');
    const clBox = document.getElementById('xdcClosed');
    if (clBox) safeSetHTML(clBox, (res.recent_closed || []).map(c => `<div>· ${xdcEsc(c.card_topic || c.decision)} <span style="color:var(--dim)">${xdcEsc(c.conclusion || '')}</span></div>`).join('') || '<div style="color:var(--dim)">无</div>');
}

async function xiaoyuCardAct(id, act) {
    const note = (document.getElementById(`xdcNote_${id}`)?.value || '').trim();
    const review = (document.getElementById(`xdcDate_${id}`)?.value || '').trim();
    if (act === '放手' && !note) { alert('放手要写一句原因'); return; }
    if (act === '定期限' && !review) { alert('定期限要先选一个日期'); return; }
    if (!confirm(`确认对这张卡「${act}」？会写进决策日志。`)) return;
    const res = await api('xiaoyu_decision_card_act', { id, act, note, review });
    if (!res || !res.success) { alert(`没写成：${res?.error || '未知错误'}`); return; }
    await loadXiaoyuDecisionCard();
}

window.loadXiaoyuDecisionCard = loadXiaoyuDecisionCard;
window.xiaoyuCardAct = xiaoyuCardAct;
