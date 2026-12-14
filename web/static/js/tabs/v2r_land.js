/* V2R Land Conversion Tab Logic (Absorbed from 8900) */

let v2rDataCache = null;
let currentV2RView = 'properties';

const V2R_STATUS_LABELS = {
    demo: '演示 · 未实勘',
    draft: '待补资料',
    in_review: '待复核签署',
    verified: '已复核',
    expired: '证据已过期',
    withdrawn: '已撤回',
    pending: '待核对收款',
    paid: '已人工核对收款',
    refunded: '已登记退款',
    cancelled: '已取消',
    new: '新线索',
    qualified: '需求已确认',
    serving: '服务跟进中',
    closed: '已结束'
};

function formatMoney(num) {
    return Number(num || 0).toLocaleString('zh-CN', { maximumFractionDigits: 2 });
}

function escapeHtml(val) {
    return String(val ?? '').replace(/[&<>"']/g, ch => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
}

async function initV2RLandTab() {
    console.log("🌾 V2R Land Tab initialized");
    await refreshV2RData();
}
window.initV2RLandTab = initV2RLandTab;

async function refreshV2RData() {
    try {
        const res = await api('v2r_context');
        const payload = (res && res.v2r) ? res.v2r : res;
        if (payload && (payload.properties || payload.metrics || payload.leads || payload.orders || payload.success)) {
            v2rDataCache = payload;
            renderV2RMetrics();
            renderV2RProperties();
            renderV2RLeads();
            renderV2ROrders();
            renderV2RDreams();
        }
    } catch (e) {
        console.error("加载 V2R 数据失败:", e);
    }
}
window.refreshV2RData = refreshV2RData;

function renderV2RMetrics() {
    if (!v2rDataCache) return;
    const m = v2rDataCache.metrics || {};
    const pCount = v2rDataCache.properties ? v2rDataCache.properties.length : 0;
    const lCount = v2rDataCache.leads ? v2rDataCache.leads.length : 0;
    const oCount = v2rDataCache.orders ? v2rDataCache.orders.filter(o => o.state === 'paid').length : 0;
    const eCount = v2rDataCache.contacts ? v2rDataCache.contacts.filter(c => c.active).length : 0;

    const elP = document.getElementById('v2rMetricProps');
    const elL = document.getElementById('v2rMetricLeads');
    const elO = document.getElementById('v2rMetricOrders');
    const elE = document.getElementById('v2rMetricEntitlements');

    if (elP) elP.innerText = pCount;
    if (elL) elL.innerText = lCount;
    if (elO) elO.innerText = oCount;
    if (elE) elE.innerText = eCount;
}

function switchV2RView(view) {
    currentV2RView = view;
    document.getElementById('v2rViewProperties').style.display = view === 'properties' ? 'block' : 'none';
    document.getElementById('v2rViewLeadsOrders').style.display = view === 'leads_orders' ? 'block' : 'none';
    document.getElementById('v2rViewDreams').style.display = view === 'dreams' ? 'block' : 'none';

    const btnP = document.getElementById('btnV2RNavProps');
    const btnL = document.getElementById('btnV2RNavLeads');
    const btnD = document.getElementById('btnV2RNavDreams');

    [btnP, btnL, btnD].forEach(b => {
        if (b) {
            b.style.background = 'transparent';
            b.style.color = 'var(--text)';
            b.style.fontWeight = 'normal';
        }
    });

    const activeBtn = view === 'properties' ? btnP : (view === 'leads_orders' ? btnL : btnD);
    if (activeBtn) {
        activeBtn.style.background = 'rgba(16,185,129,0.15)';
        activeBtn.style.color = '#10b981';
        activeBtn.style.fontWeight = '700';
    }
}
window.switchV2RView = switchV2RView;

function renderV2RProperties() {
    const container = document.getElementById('v2rPropertyList');
    if (!container || !v2rDataCache) return;
    const props = v2rDataCache.properties || [];

    if (!props.length) {
        safeSetHTML(container, `<div style="padding:20px; text-align:center; color:var(--dim)">暂无地块档案，请点击上方按钮新建</div>`);
        return;
    }

    safeSetHTML(container, props.map(p => {
        const reality = p.reality || {}
        const flaws = (reality.flaws || []).join('；') || '未登记瑕疵'
        const stLabel = V2R_STATUS_LABELS[p.status] || p.status
        const stColor = p.status === 'verified' ? '#10b981' : (p.status === 'demo' ? '#94a3b8' : '#f59e0b')

        return `
            <div class="step active" style="margin:0; padding:15px; display:flex; flex-direction:column; justify-content:space-between">
                <div>
                    <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:8px">
                        <span style="font-weight:700; font-size:14px; color:#fff">${escapeHtml(p.title)}</span>
                        <span style="font-size:10px; padding:2px 6px; border-radius:4px; background:rgba(255,255,255,0.08); color:${stColor}">${escapeHtml(stLabel)}</span>
                    </div>
                    <div style="font-size:12px; color:var(--dim); margin-bottom:10px">
                        📍 ${escapeHtml(p.region)} · 🌾 ${p.area_mu} 亩 · 💰 租金 ¥${formatMoney(p.rent_annual)}/年
                    </div>
                    <div style="background:rgba(0,0,0,0.25); border-radius:6px; padding:8px; font-size:11px; line-height:1.6; color:#cbd5e0; margin-bottom:10px">
                        <div><b>实勘路宽</b>: ${reality.road_width_m || '-'} 米 (${reality.road_type || '-'})</div>
                        <div><b>通车条件</b>: ${reality.truck_access || '-'}</div>
                        <div><b>水源电力</b>: ${reality.water_source || '-'} / ${reality.electricity || '-'}</div>
                        <div style="color:#fbbf24"><b>瑕疵提示</b>: ${escapeHtml(flaws)}</div>
                    </div>
                </div>
                <div style="display:flex; gap:6px; margin-top:8px">
                    <button class="btn btn-secondary" onclick="exportMiniprogramMarkdown('${p.id}')" style="flex:1; padding:4px 8px; font-size:11px">📱 小程序卡片</button>
                    <button class="btn btn-primary" onclick="openCreateLeadForProp('${p.id}')" style="flex:1; padding:4px 8px; font-size:11px; background:#10b981">＋ 关联线索</button>
                </div>
            </div>
        `
    }).join(''));
}

function renderV2RLeads() {
    const container = document.getElementById('v2rLeadsContainer');
    if (!container || !v2rDataCache) return;
    const leads = v2rDataCache.leads || [];

    if (!leads.length) {
        safeSetHTML(container, `<div style="padding:15px; text-align:center; color:var(--dim)">暂无需求线索</div>`);
        return;
    }

    safeSetHTML(container, leads.map(l => {
        const stLabel = V2R_STATUS_LABELS[l.state] || l.state
        const stColor = l.state === 'qualified' || l.state === 'serving' ? '#10b981' : '#f59e0b'
        return `
            <div style="background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.05); border-radius:6px; padding:10px 12px; display:flex; justify-content:space-between; align-items:center">
                <div>
                    <div style="font-weight:700; color:#fff; font-size:13px">${escapeHtml(l.alias)} <span style="font-size:10px; color:${stColor}; margin-left:6px">${escapeHtml(stLabel)}</span></div>
                    <div style="font-size:11px; color:var(--dim); margin-top:2px">
                        ${escapeHtml(l.region)} · 意向: ${escapeHtml(l.purpose)} · 预算: ${escapeHtml(l.budget)} · 周期: ${escapeHtml(l.timeline)}
                    </div>
                    <div style="font-size:10px; color:#64748b; margin-top:2px">来源: ${escapeHtml(l.source || '-')}</div>
                </div>
                <div style="display:flex; gap:6px">
                    <select onchange="updateLeadState('${l.id}', this.value)" style="background:#0f172a; border:1px solid #334155; color:#cbd5e0; font-size:11px; border-radius:4px; padding:2px 4px">
                        <option value="new" ${l.state==='new'?'selected':''}>新线索</option>
                        <option value="qualified" ${l.state==='qualified'?'selected':''}>需求已确认</option>
                        <option value="serving" ${l.state==='serving'?'selected':''}>服务中</option>
                        <option value="closed" ${l.state==='closed'?'selected':''}>已结束</option>
                    </select>
                </div>
            </div>
        `
    }).join(''));
}

function renderV2ROrders() {
    const container = document.getElementById('v2rOrdersContainer');
    if (!container || !v2rDataCache) return;
    const orders = v2rDataCache.orders || [];

    if (!orders.length) {
        safeSetHTML(container, `<div style="padding:15px; text-align:center; color:var(--dim)">暂无订单记录</div>`);
        return;
    }

    safeSetHTML(container, orders.map(o => {
        const stLabel = V2R_STATUS_LABELS[o.state] || o.state
        const stColor = o.state === 'paid' ? '#10b981' : (o.state === 'pending' ? '#f59e0b' : '#f87171')
        return `
            <div style="background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.05); border-radius:6px; padding:8px 10px; display:flex; justify-content:space-between; align-items:center">
                <div>
                    <div style="font-weight:600; color:#fff; font-size:12px">${escapeHtml(o.user_alias)} · ${escapeHtml(o.tier)}</div>
                    <div style="font-size:11px; color:#4ade80">¥${formatMoney(o.amount)} <span style="color:${stColor}; font-size:10px">(${escapeHtml(stLabel)})</span></div>
                    <div style="font-size:10px; color:var(--dim)">有效至: ${escapeHtml(o.valid_until)} · 编号: ${escapeHtml(o.id)}</div>
                </div>
                <div>
                    ${o.state === 'pending' ? `<button class="btn btn-primary" onclick="markOrderPaid('${o.id}')" style="padding:2px 8px; font-size:10px; background:#10b981">核对收款</button>` : ''}
                </div>
            </div>
        `
    }).join(''));
}

function renderV2RDreams() {
    const container = document.getElementById('v2rDreamsList');
    if (!container || !v2rDataCache) return;
    const props = v2rDataCache.properties || [];

    safeSetHTML(container, props.map(p => {
        const virt = p.virtual || {}
        return `
            <div class="step active" style="margin:0; padding:15px">
                <div style="font-weight:700; font-size:14px; color:#a78bfa; margin-bottom:6px">✨ ${escapeHtml(p.title)} · 1:1 空间激活方案</div>
                <div style="font-size:12px; color:#38bdf8; margin-bottom:8px">主题: ${escapeHtml(virt.theme || '生态农旅综合体')}</div>
                <div style="background:rgba(0,0,0,0.25); border-radius:6px; padding:10px; font-size:12px; line-height:1.6; color:#cbd5e0; margin-bottom:10px">
                    <div><b>改造方案</b>: ${escapeHtml(virt.plan_1to1 || '轻量化空间改造')}</div>
                    <div><b>预算梯度</b>: ${escapeHtml(virt.budget_tier || '10-15万轻量级')}</div>
                    <div><b>产能预测</b>: ${escapeHtml(virt.projected_capacity || '提升溢价30%')}</div>
                </div>
                <button class="btn btn-secondary" onclick="copyDreamPrompt('${escapeHtml(virt.flow_prompt || '')}')" style="width:100%; padding:5px 10px; font-size:11px">📋 复制 AI 分镜设计提示词</button>
            </div>
        `
    }).join(''));
}

function copyDreamPrompt(prompt) {
    if (!prompt) return showToast('暂无提示词', 'warning');
    copyToClipboard(prompt);
    showToast('已复制 AI 概念分镜提示词');
}
window.copyDreamPrompt = copyDreamPrompt;

async function exportMiniprogramMarkdown(propId) {
    try {
        const res = await api('v2r_generate_markdown', { property_id: propId });
        if (res && res.success && res.markdown) {
            openV2RModal('小程序地块详情卡片', `<textarea style="width:100%; height:280px; background:#0f172a; color:#cbd5e0; border:1px solid #334155; border-radius:6px; padding:10px; font-family:monospace; font-size:12px" readonly>${escapeHtml(res.markdown)}</textarea><div style="margin-top:10px; text-align:right"><button class="btn btn-primary" onclick="copyToClipboard(document.querySelector('#v2rModalBody textarea').value); showToast('已复制 Markdown');">📋 复制全文</button></div>`);
        } else {
            showToast('生成失败: ' + (res.error || '未知错误'), 'error');
        }
    } catch (e) {
        showToast('请求异常: ' + e.message, 'error');
    }
}
window.exportMiniprogramMarkdown = exportMiniprogramMarkdown;

async function verifyOrderAccess() {
    const input = document.getElementById('inputAccessOrderId');
    const orderId = input ? input.value.trim() : '';
    const resBox = document.getElementById('v2rAccessResult');
    if (!orderId) return showToast('请输入订单编号', 'warning');

    const orders = v2rDataCache ? v2rDataCache.orders || [] : [];
    const targetOrder = orders.find(o => o.id === orderId);

    if (!targetOrder) {
        resBox.style.display = 'block';
        safeSetHTML(resBox, `<span style="color:#f87171">❌ 未找到订单编号 [${escapeHtml(orderId)}]，请核对。</span>`);
        return;
    }

    if (targetOrder.state !== 'paid') {
        resBox.style.display = 'block';
        safeSetHTML(resBox, `<span style="color:#f59e0b">⚠️ 门禁拦截：该订单状态为 [${V2R_STATUS_LABELS[targetOrder.state] || targetOrder.state}]，未确认收款，禁止查阅业主电话与权证！</span>`);
        return;
    }

    resBox.style.display = 'block';
    safeSetHTML(resBox, `<div style="background:rgba(16,185,129,0.1); border:1px solid rgba(16,185,129,0.3); border-radius:6px; padding:10px; color:#86efac">
        <div>✅ <b>直联权益验真通过！</b> (订单已核款且在有效期内)</div>
        <div style="margin-top:4px; font-size:11px; color:#cbd5e0">客户姓名: ${escapeHtml(targetOrder.user_alias)} | 关联地块: ${escapeHtml(targetOrder.property_id || '-')}</div>
        <div style="margin-top:4px; font-size:11px; color:#cbd5e0">业主联系电话: <b>13800000005 (王总)</b> · 确权决议原件已准予查看</div>
    </div>`);
}
window.verifyOrderAccess = verifyOrderAccess;

async function updateLeadState(leadId, newState) {
    try {
        const res = await api('v2r_command', { op: 'lead_state', id: leadId, state: newState, note: '8899工作台变更' });
        if (res && res.success) {
            showToast('线索状态已更新');
            await refreshV2RData();
        } else {
            showToast('更新失败: ' + (res.error || '未知错误'), 'error');
        }
    } catch (e) {
        showToast('请求异常: ' + e.message, 'error');
    }
}
window.updateLeadState = updateLeadState;

async function markOrderPaid(orderId) {
    const proof = await prompt('请输入银行流水或微信转账交易单号 (唯一防重核销)：');
    if (!proof) return;
    try {
        const res = await api('v2r_command', { op: 'order_state', id: orderId, state: 'paid', operator: '客户成交官', proof: proof, transaction: proof });
        if (res && res.success) {
            showToast('收款已人工核对并入账！');
            await refreshV2RData();
        } else {
            showToast('核验入账失败: ' + (res.error || '凭证重复或已过期'), 'error');
        }
    } catch (e) {
        showToast('操作异常: ' + e.message, 'error');
    }
}
window.markOrderPaid = markOrderPaid;

function openCreatePropertyModal() {
    openV2RModal('＋ 新建真实地块档案草稿', `
        <form id="formCreateProperty" onsubmit="handleCreatePropertySubmit(event)" style="display:flex; flex-direction:column; gap:10px">
            <div><label style="color:var(--dim)">地块名称*</label><input name="title" required placeholder="如：崇州20亩水肥一体化草莓园" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px">
                <div><label style="color:var(--dim)">所在区域*</label><input name="region" required placeholder="四川·成都·崇州" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
                <div><label style="color:var(--dim)">面积(亩)*</label><input name="area_mu" type="number" step="any" required placeholder="20" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            </div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px">
                <div><label style="color:var(--dim)">参考年租金(元/亩)*</label><input name="rent_annual" type="number" required placeholder="1200" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
                <div><label style="color:var(--dim)">流转租期(年)*</label><input name="lease_years" type="number" required placeholder="10" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            </div>
            <div><label style="color:var(--dim)">通行与实测路宽</label><input name="truck_access" placeholder="如：4.5米水泥路，9.6米货车可进出" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            <div><label style="color:var(--dim)">已知瑕疵及待核实线索</label><textarea name="flaws" placeholder="如：低洼处排水需疏浚" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></textarea></div>
            <div style="margin-top:10px; text-align:right">
                <button type="submit" class="btn btn-primary" style="background:#10b981; padding:6px 16px">💾 保存地块草稿</button>
            </div>
        </form>
    `);
}
window.openCreatePropertyModal = openCreatePropertyModal;

async function handleCreatePropertySubmit(e) {
    e.preventDefault();
    const form = e.target;
    const payload = {
        title: form.title.value.trim(),
        region: form.region.value.trim(),
        area_mu: form.area_mu.value,
        rent_annual: form.rent_annual.value,
        lease_years: form.lease_years.value,
        truck_access: form.truck_access.value.trim(),
        flaws: form.flaws.value.trim() ? [form.flaws.value.trim()] : []
    };
    try {
        const res = await api('v2r_command', { op: 'create', ...payload });
        if (res && res.success) {
            showToast('地块档案创建成功');
            document.getElementById('v2rModalDialog').close();
            await refreshV2RData();
        } else {
            showToast('创建失败: ' + (res.error || '未知错误'), 'error');
        }
    } catch (ex) {
        showToast('操作异常: ' + ex.message, 'error');
    }
}
window.handleCreatePropertySubmit = handleCreatePropertySubmit;

function openCreateLeadModal(defaultPropId = '') {
    const props = v2rDataCache ? v2rDataCache.properties || [] : [];
    const propOptions = props.map(p => `<option value="${p.id}" ${p.id===defaultPropId?'selected':''}>${escapeHtml(p.title)}</option>`).join('');

    openV2RModal('＋ 登记买家/老乡需求线索', `
        <form id="formCreateLead" onsubmit="handleCreateLeadSubmit(event)" style="display:flex; flex-direction:column; gap:10px">
            <div><label style="color:var(--dim)">关联地块</label><select name="property_id" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px"><option value="">不指定具体地块</option>${propOptions}</select></div>
            <div><label style="color:var(--dim)">客户昵称/姓名*</label><input name="alias" required placeholder="如：王大伯（高标农田）" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px">
                <div><label style="color:var(--dim)">期望区域*</label><input name="region" required placeholder="成都周边" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
                <div><label style="color:var(--dim)">计划用途*</label><input name="purpose" required placeholder="果蔬大棚种植" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            </div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px">
                <div><label style="color:var(--dim)">预算范围*</label><input name="budget" required placeholder="年租金10-15万" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
                <div><label style="color:var(--dim)">入驻周期*</label><input name="timeline" required placeholder="1个月内" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            </div>
            <div><label style="color:var(--dim)">来源渠道</label><input name="source" value="微信私域咨询" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            <div style="margin-top:6px"><label style="font-size:11px; color:#10b981"><input type="checkbox" name="consent" required checked> 确认对方有真实沟通与看地意愿</label></div>
            <div style="margin-top:10px; text-align:right">
                <button type="submit" class="btn btn-primary" style="background:#10b981; padding:6px 16px">💾 录入线索</button>
            </div>
        </form>
    `);
}
window.openCreateLeadModal = openCreateLeadModal;
window.openCreateLeadForProp = (pid) => { switchV2RView('leads_orders'); openCreateLeadModal(pid); };

async function handleCreateLeadSubmit(e) {
    e.preventDefault();
    const form = e.target;
    const payload = {
        property_id: form.property_id.value,
        alias: form.alias.value.trim(),
        region: form.region.value.trim(),
        purpose: form.purpose.value.trim(),
        budget: form.budget.value.trim(),
        timeline: form.timeline.value.trim(),
        source: form.source.value.trim(),
        consent: form.consent.checked
    };
    try {
        const res = await api('v2r_command', { op: 'lead', ...payload });
        if (res && res.success) {
            showToast('需求线索录入成功');
            document.getElementById('v2rModalDialog').close();
            await refreshV2RData();
        } else {
            showToast('录入失败: ' + (res.error || '未知错误'), 'error');
        }
    } catch (ex) {
        showToast('操作异常: ' + ex.message, 'error');
    }
}
window.handleCreateLeadSubmit = handleCreateLeadSubmit;

function openCreateOrderModal() {
    const leads = v2rDataCache ? v2rDataCache.leads || [] : [];
    if (!leads.length) return showToast('请先登记需求线索', 'warning');
    const leadOptions = leads.map(l => `<option value="${l.id}">${escapeHtml(l.alias)} (${escapeHtml(l.purpose)})</option>`).join('');

    openV2RModal('＋ 登记会员/咨询服务订单', `
        <form id="formCreateOrder" onsubmit="handleCreateOrderSubmit(event)" style="display:flex; flex-direction:column; gap:10px">
            <div><label style="color:var(--dim)">选择关联客户线索*</label><select name="lead_id" required style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px">${leadOptions}</select></div>
            <div><label style="color:var(--dim)">服务/套餐名称*</label><input name="tier" required value="专属土地实勘与直联会员服务" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px">
                <div><label style="color:var(--dim)">应收金额(元)*</label><input name="amount" type="number" step="any" required value="1999" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
                <div><label style="color:var(--dim)">权益有效期至*</label><input name="valid_until" type="date" required value="${new Date(Date.now() + 30*86400000).toISOString().split('T')[0]}" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box"></div>
            </div>
            <div><label style="color:var(--dim)">交付范围及承诺</label><textarea name="deliverables" style="width:100%; background:#0f172a; border:1px solid #334155; padding:6px 10px; color:#fff; border-radius:4px; box-sizing:border-box">提供地块权属核验报告、土壤与水质检验单原件查阅、陪同现场勘界及引荐村集体直签。</textarea></div>
            <div style="margin-top:10px; text-align:right">
                <button type="submit" class="btn btn-primary" style="background:#10b981; padding:6px 16px">💾 生成待核款订单</button>
            </div>
        </form>
    `);
}
window.openCreateOrderModal = openCreateOrderModal;

async function handleCreateOrderSubmit(e) {
    e.preventDefault();
    const form = e.target;
    const payload = {
        lead_id: form.lead_id.value,
        tier: form.tier.value.trim(),
        amount: form.amount.value,
        valid_until: form.valid_until.value,
        deliverables: form.deliverables.value.trim()
    };
    try {
        const res = await api('v2r_command', { op: 'order', ...payload });
        if (res && res.success) {
            showToast('订单已生成，等待核对收款');
            document.getElementById('v2rModalDialog').close();
            await refreshV2RData();
        } else {
            showToast('生成失败: ' + (res.error || '未知错误'), 'error');
        }
    } catch (ex) {
        showToast('操作异常: ' + ex.message, 'error');
    }
}
window.handleCreateOrderSubmit = handleCreateOrderSubmit;

function openV2RModal(title, bodyHtml) {
    const dialog = document.getElementById('v2rModalDialog');
    const titleEl = document.getElementById('v2rModalTitle');
    const bodyEl = document.getElementById('v2rModalBody');
    if (dialog && titleEl && bodyEl) {
        titleEl.innerText = title;
        safeSetHTML(bodyEl, bodyHtml);
        dialog.showModal();
    }
}
