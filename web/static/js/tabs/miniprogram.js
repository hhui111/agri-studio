/* 📱 WeChat Mini Program Database Tab Controller Logic */

// 本地数据缓存，以便在前端极速筛选过滤
let ALL_CUSTOMERS_CACHE = [];
let CURRENT_TYPE_FILTER = 'all';

function maskPhone(phone) {
    const s = String(phone || '').trim();
    if (!s) return '—';
    if (s.length < 7) return s.slice(0, 2) + '***';
    return s.slice(0, 3) + '****' + s.slice(-4);
}

function maskWechat(wechat) {
    const s = String(wechat || '').trim();
    if (!s) return '—';
    if (s.length <= 4) return s[0] + '***';
    return s.slice(0, 2) + '****' + s.slice(-2);
}

async function initMiniProgramTab() {
    console.log("[MiniProgram Tab] Initializing...");
    await Promise.allSettled([
        loadMiniProgramSyncStatus(),
        loadMiniProgramPublicAssets(),
        loadMiniProgramResourceCards(),
        loadMiniProgramCustomers(),
        loadMonetizationOverview()
    ]);
}

async function loadMonetizationOverview() {
    const statsBox = document.getElementById('monetizationStatsCards');
    const ordersBox = document.getElementById('monetizationOrderList');
    const membersBox = document.getElementById('monetizationMemberList');
    if (!statsBox || !ordersBox || !membersBox) return;
    try {
        const [orderRes, memberRes, ordersRes, membersRes] = await Promise.all([
            api('growth.order_stats'),
            api('growth.member_stats'),
            api('growth.list_orders', { limit: 8 }),
            api('growth.list_members', { limit: 8, status: 'active' })
        ]);
        for (const result of [orderRes, memberRes, ordersRes, membersRes]) {
            if (!result?.success) throw new Error(result?.error || '付费台账读取失败');
        }
        const os = orderRes.stats || {};
        const ms = memberRes.stats || {};
        const cards = [
            ['今日订单', os.today_orders || 0],
            ['今日信息费', `¥${Number(os.today_revenue || 0).toFixed(2)}`],
            ['累计实付', os.paid_orders || 0],
            ['累计收入', `¥${Number(os.total_revenue || 0).toFixed(2)}`],
            ['月度会员', ms.monthly || 0],
            ['年度会员', ms.yearly || 0]
        ];
        safeSetHTML(statsBox, cards.map(([label, value]) => `
            <div style="padding:9px; border:1px solid rgba(16,185,129,.18); border-radius:8px; background:rgba(16,185,129,.05)">
                <div style="color:var(--dim)">${escapeHtml(label)}</div>
                <div style="font-size:17px; font-weight:800; color:#10b981; margin-top:3px">${escapeHtml(value)}</div>
            </div>`).join(''));

        const orders = Array.isArray(ordersRes.orders) ? ordersRes.orders : [];
        safeSetHTML(ordersBox, orders.length ? orders.map(order => `
            <div style="padding:7px 8px; border-bottom:1px solid var(--border)">
                <b>${escapeHtml(order.order_id || '')}</b> · ${escapeHtml(order.order_type || '')}
                <span style="float:right; color:${order.paid && !order.refunded ? '#10b981' : '#f59e0b'}">¥${Number(order.amount || 0).toFixed(2)} · ${order.refunded ? '已退款' : (order.paid ? '已支付' : '待支付')}</span>
                <div style="color:var(--dim); margin-top:2px">客户 ${escapeHtml(order.customer_id || '')} · 资源 ${escapeHtml(order.resource_id || '—')}</div>
            </div>`).join('') : '<div style="padding:10px;color:var(--dim)">暂无本地订单记录。</div>');

        const members = Array.isArray(membersRes.members) ? membersRes.members : [];
        safeSetHTML(membersBox, members.length ? members.map(member => `
            <div style="padding:7px 8px; border-bottom:1px solid var(--border)">
                <b>${escapeHtml(member.customer_id || '')}</b> · ${escapeHtml(member.tier || '')}
                <span style="float:right;color:#10b981">剩余 ${Math.max(0, Number(member.view_quota || 0) - Number(member.view_used || 0))} 次</span>
                <div style="color:var(--dim); margin-top:2px">有效期至 ${escapeHtml(member.expire_at || '—')}</div>
            </div>`).join('') : '<div style="padding:10px;color:var(--dim)">暂无有效会员。</div>');
    } catch (error) {
        const message = escapeHtml(error.message || '未知错误');
        safeSetHTML(statsBox, `<div style="color:var(--warn)">读取失败：${message}</div>`);
        safeSetHTML(ordersBox, '—');
        safeSetHTML(membersBox, '—');
    }
}

async function loadMiniProgramSyncStatus() {
    const box = document.getElementById('miniprogramSyncStatusCards');
    if (!box) return;
    try {
        const res = await api('wechat_miniprogram_sync_status');
        if (!res || !res.success) throw new Error(res?.error || '同步状态读取失败');
        const cells = [
            ['云数据库', res.cloudbase_status || '未知'],
            ['资源方', `${res.resource_count || 0} 条`],
            ['需求方', `${res.requirement_count || 0} 条`],
            ['公开横屏素材', `${res.public_asset_count || 0} 条`],
            ['敏感过滤', `${res.sensitive_filtered || 0} 条`],
            ['比例不符', `${res.non_horizontal_filtered || 0} 条`],
            ['最近同步', res.last_synced_at ? new Date(res.last_synced_at).toLocaleString() : '—']
        ];
        safeSetHTML(box, cells.map(([k,v]) => `<div style="padding:10px; border:1px solid rgba(16,185,129,0.18); border-radius:8px; background:rgba(16,185,129,0.06)"><div style="color:var(--dim)">${escapeHtml(k)}</div><div style="font-size:16px; font-weight:700; color:#10b981; margin-top:4px">${escapeHtml(v)}</div></div>`).join(''));
    } catch (e) {
        safeSetHTML(box, `<div style="color:var(--warn)">❌ 同步状态读取失败：${escapeHtml(e.message)}</div>`);
    }
}

async function loadMiniProgramPublicAssets() {
    const box = document.getElementById('miniprogramPublicAssetsPanel');
    if (!box) return;
    try {
        const res = await api('wechat_miniprogram_public_assets');
        if (!res || !res.success) throw new Error(res?.error || '公开素材读取失败');
        const assets = res.assets || [];
        safeSetHTML(box, `公开横屏素材 <b style="color:#10b981">${res.total_public_assets || 0}</b> 条；敏感过滤 <b style="color:#f59e0b">${res.sensitive_filtered || 0}</b> 条；比例不符 <b style="color:#94a3b8">${res.non_horizontal_filtered || 0}</b> 条` +
            (assets.length ? `<div style="margin-top:8px; display:flex; gap:6px; flex-wrap:wrap">${assets.slice(0,8).map(a => `<span style="padding:4px 8px; border-radius:999px; background:rgba(255,255,255,0.06); color:#d1fae5">${escapeHtml(a.name || '素材')} · ${escapeHtml(a.aspect_ratio || '')}</span>`).join('')}</div>` : `<div style="margin-top:8px;color:var(--dim)">暂无可直接用于小程序的公开横屏素材。</div>`));
    } catch (e) {
        safeSetHTML(box, `<span style="color:var(--warn)">❌ 公开素材读取失败：${escapeHtml(e.message)}</span>`);
    }
}

async function loadMiniProgramResourceCards() {
    const box = document.getElementById('miniprogramResourceCardsGrid');
    if (!box) return;
    try {
        const res = await api('wechat_miniprogram_resource_cards');
        if (!res || !res.success) throw new Error(res?.error || '资源卡片读取失败');
        const cards = res.cards || [];
        if (!cards.length) {
            safeSetHTML(box, '<div style="color:var(--dim)">暂无可预览资源卡。</div>');
            return;
        }
        safeSetHTML(box, cards.slice(0, 6).map(c => `
            <div style="border:1px solid rgba(16,185,129,0.18); border-radius:12px; padding:12px; background:var(--inset)">
                <div style="font-size:15px; font-weight:800; color:var(--text); margin-bottom:6px">${escapeHtml(c.title || '')}</div>
                <div style="color:var(--accent); margin-bottom:8px">${escapeHtml(c.location || '')} · ${Number(c.area || 0)}亩 · ${escapeHtml(c.land_type || '')}</div>
                <div style="display:flex; gap:5px; flex-wrap:wrap; margin-bottom:8px">${(c.selling_points || []).map(p => `<span style="padding:3px 7px; border-radius:999px; background:rgba(16,185,129,0.12); color:#047857">${escapeHtml(p)}</span>`).join('')}</div>
                <div style="color:var(--dim); min-height:32px; margin-bottom:8px">${escapeHtml(c.summary || '暂无公开详情')}</div>
                <div style="display:flex; justify-content:space-between; align-items:center; color:#93c5fd">
                    <span>跟进：${escapeHtml(c.crm_follow_status || '新线索')} · 评分 ${Number(c.lead_score || 0)} · ${escapeHtml(c.sync_status || '待同步')}</span>
                    <b>${escapeHtml(c.cta || '咨询')}</b>
                </div>
            </div>
        `).join(''));
    } catch (e) {
        safeSetHTML(box, `<div style="color:var(--warn)">❌ 资源卡片读取失败：${escapeHtml(e.message)}</div>`);
    }
}

async function loadMiniProgramCustomers() {
    const tbody = document.getElementById("miniprogramCustomersTableBody");
    const countLabel = document.getElementById("customerCountLabel");
    if (!tbody) return;
    
    safeSetHTML(tbody, `<tr><td colspan="9" style="padding:30px; text-align:center; color:var(--dim)">⏳ 正在同步小程序云数据库...</td></tr>`);
    
    try {
        const res = await api("wechat_miniprogram_list");
        if (res && res.success) {
            ALL_CUSTOMERS_CACHE = res.customers || [];
            renderCustomersTable();
        } else {
            safeSetHTML(tbody, `<tr><td colspan="9" style="padding:30px; text-align:center; color:var(--warn)">❌ 同步数据失败: ${res.error || "未知"}</td></tr>`);
        }
    } catch (e) {
        safeSetHTML(tbody, `<tr><td colspan="9" style="padding:30px; text-align:center; color:var(--warn)">❌ 网络请求异常: ${e.message}</td></tr>`);
    }
}

function renderCustomersTable() {
    const tbody = document.getElementById("miniprogramCustomersTableBody");
    const countLabel = document.getElementById("customerCountLabel");
    if (!tbody) return;
    
    // 前端过滤
    const filtered = ALL_CUSTOMERS_CACHE.filter(c => {
        if (CURRENT_TYPE_FILTER === 'all') return true;
        return c.type === CURRENT_TYPE_FILTER;
    });
    
    countLabel.innerText = `已筛选展示 ${filtered.length} 条记录 (总共 ${ALL_CUSTOMERS_CACHE.length} 条)`;
    
    if (filtered.length === 0) {
        safeSetHTML(tbody, `<tr><td colspan="9" style="padding:30px; text-align:center; color:var(--dim)">📁 暂无该类型的商机记录</td></tr>`);
        return;
    }
    
    tbody.innerHTML = "";
    filtered.forEach(c => {
        const tr = document.createElement("tr");
        tr.style.cssText = "border-bottom:1px solid rgba(255,255,255,0.05); transition:background 0.2s";
        tr.className = "customer-row";
        
        const typeBadge = c.type === "resource" ? 
            `<span style="background:rgba(16,185,129,0.15); color:#10b981; padding:2px 8px; border-radius:4px; font-size:11px; font-weight:600">🤝 资源 (出租)</span>` : 
            `<span style="background:rgba(59,130,246,0.15); color:#3b82f6; padding:2px 8px; border-radius:4px; font-size:11px; font-weight:600">🔎 需求 (寻地)</span>`;
            
        safeSetHTML(tr, `
            <td style="padding:12px 10px; font-family:monospace; font-size:11px; color:var(--dim)">${escapeHtml(c.id)}</td>
            <td style="padding:12px 10px; font-weight:600; color:var(--text)">${escapeHtml(c.name)}</td>
            <td style="padding:12px 10px">${escapeHtml(maskPhone(c.phone))}</td>
            <td style="padding:12px 10px">${escapeHtml(maskWechat(c.wechat))}</td>
            <td style="padding:12px 10px">${typeBadge}</td>
            <td style="padding:12px 10px">${escapeHtml(c.landLocation || '—')}</td>
            <td style="padding:12px 10px; text-align:right; font-weight:600; color:var(--accent2)">${c.landArea || 0}</td>
            <td style="padding:12px 10px">${escapeHtml(c.landType || '—')}</td>
            <td style="padding:12px 10px; text-align:center; display:flex; gap:6px; justify-content:center">
                <button class="btn btn-secondary btn-small" data-customer-id="${escapeHtml(c.id)}" style="font-size:11px; padding:3px 8px; border-radius:4px" onclick="openEditCustomerModal(this.dataset.customerId)">✏️ 编辑</button>
                <button class="btn btn-danger btn-small" data-customer-id="${escapeHtml(c.id)}" data-customer-name="${escapeHtml(c.name)}" style="font-size:11px; padding:3px 8px; border-radius:4px" onclick="deleteCustomerRecord(this.dataset.customerId, this.dataset.customerName)">🗑️ 删除</button>
            </td>
        `);
        tbody.appendChild(tr);
    });
}

function filterCustomerType(type) {
    CURRENT_TYPE_FILTER = type;
    document.querySelectorAll("#customerTypeFilters button").forEach(btn => {
        btn.classList.remove("active");
    });
    const activeBtn = document.getElementById(`filter-${type}`);
    if (activeBtn) activeBtn.classList.add("active");
    
    renderCustomersTable();
}

function openAddCustomerModal() {
    document.getElementById("modalCustomerId").value = "";
    document.getElementById("modalCustomerName").value = "";
    document.getElementById("modalCustomerType").value = "resource";
    document.getElementById("modalCustomerPhone").value = "";
    document.getElementById("modalCustomerWechat").value = "";
    document.getElementById("modalCustomerLocation").value = "";
    document.getElementById("modalCustomerArea").value = "0";
    document.getElementById("modalCustomerLandType").value = "";
    document.getElementById("modalCustomerDesc").value = "";
    
    document.getElementById("customerModalTitle").innerText = "➕ 新建商机客户记录";
    document.getElementById("customerModal").style.display = "flex";
}

async function openEditCustomerModal(id) {
    showToast("正在获取详情...", "info");
    try {
        const res = await api("wechat_miniprogram_get", { id: id });
        if (res && res.success && res.customer) {
            const c = res.customer;
            document.getElementById("modalCustomerId").value = c.id || "";
            document.getElementById("modalCustomerName").value = c.name || "";
            document.getElementById("modalCustomerType").value = c.type || "resource";
            document.getElementById("modalCustomerPhone").value = c.phone || "";
            document.getElementById("modalCustomerWechat").value = c.wechat || "";
            document.getElementById("modalCustomerLocation").value = c.landLocation || "";
            document.getElementById("modalCustomerArea").value = c.landArea || "0";
            document.getElementById("modalCustomerLandType").value = c.landType || "";
            document.getElementById("modalCustomerDesc").value = c.description || "";
            
            document.getElementById("customerModalTitle").innerText = "✏️ 编辑商机客户记录";
            document.getElementById("customerModal").style.display = "flex";
        } else {
            showToast("获取客户数据失败", "error");
        }
    } catch (e) {
        showToast(`读取异常: ${e.message}`, "error");
    }
}

function closeCustomerModal() {
    document.getElementById("customerModal").style.display = "none";
}

async function saveCustomerModal() {
    const id = document.getElementById("modalCustomerId").value;
    const name = document.getElementById("modalCustomerName").value.trim();
    const type = document.getElementById("modalCustomerType").value;
    const phone = document.getElementById("modalCustomerPhone").value.trim();
    const wechat = document.getElementById("modalCustomerWechat").value.trim();
    const landLocation = document.getElementById("modalCustomerLocation").value.trim();
    const landArea = parseFloat(document.getElementById("modalCustomerArea").value) || 0;
    const landType = document.getElementById("modalCustomerLandType").value.trim();
    const description = document.getElementById("modalCustomerDesc").value.trim();
    
    if (!name) {
        alert("请输入客户姓名！");
        return;
    }
    
    const customerData = {
        name, type, phone, wechat, landLocation, landArea, landType, description
    };
    
    const saveBtn = document.getElementById("modalSaveBtn");
    saveBtn.disabled = true;
    saveBtn.innerText = "⏳ 正在保存到云端...";
    
    try {
        let res;
        if (id) {
            // 编辑更新
            res = await api("wechat_miniprogram_update", { id: id, updates: customerData });
        } else {
            // 新建创建
            res = await api("wechat_miniprogram_add", { customer: customerData });
        }
        
        if (res && res.success) {
            showToast("🎉 商机信息保存成功！", "success");
            closeCustomerModal();
            await loadMiniProgramCustomers(); // 刷新列表
        } else {
            showToast(`❌ 保存失败: ${res.error}`, "error");
        }
    } catch (e) {
        showToast(`❌ 保存异常: ${e.message}`, "error");
    } finally {
        saveBtn.disabled = false;
        saveBtn.innerText = "💾 确认保存";
    }
}

async function deleteCustomerRecord(id, name) {
    if (!await confirm(`确定要彻底删除客户 [ ${name} ] 的商机记录吗？\n警告：删除后无法恢复！`)) {
        return;
    }
    
    showToast("正在删除云端数据...", "info");
    try {
        const res = await api("wechat_miniprogram_delete", { id: id });
        if (res && res.success) {
            showToast("🗑️ 记录已成功删除！", "success");
            await loadMiniProgramCustomers(); // 刷新列表
        } else {
            showToast(`❌ 删除失败: ${res.error}`, "error");
        }
    } catch (e) {
        showToast(`❌ 删除异常: ${e.message}`, "error");
    }
}

// 绑定初始化入口到 window
window.initMiniProgramTab = initMiniProgramTab;
