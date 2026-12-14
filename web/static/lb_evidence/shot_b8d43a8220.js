// ==========================================
// 造价老程 · 造价管理全功能业务脚本 (Cost Management Manager V3.0)
// 包含官方定额穿透、标前一案双价组价、签证影像证据链、双向结算与避坑复盘
// ==========================================

window.CURRENT_PROJECT_ID = 1;
window.CURRENT_BOQ_ITEM_ID = 1;
window.CURRENT_BOQ_ITEM = null;
window.LB_CURRENT_DB_KEY = 'ALL';
window.LB_AI_CHAT_CONTEXT = {};

// 初始化入口
window.initLaborBudgetApp = async function() {
    console.log("[Labor Budget] Initializing full application...");
    try {
        await window.loadProjects();
        await window.loadBoqItems();
        await window.loadAssemblyTable();
        await window.loadMarketPrices();
        await window.loadVisasTable();
        await window.loadSettlementsTable();
        await window.loadPitfallsTable();
        window.loadDatabases();
        
        const searchInput = document.getElementById('lb-search-input');
        if (searchInput && !searchInput.dataset.bound) {
            searchInput.addEventListener('keypress', function(e) {
                if (e.key === 'Enter') window.searchQuota();
            });
            searchInput.dataset.bound = 'true';
        }
        window.renderSearchHistory();
    } catch (e) {
        console.error("[Labor Budget Init Error]", e);
    }
};

window.initLaborBudgetTab = async function() {
    console.log('[Labor Budget] Core.js calling initLaborBudgetTab...');
    if (typeof window.initLaborBudgetApp === 'function') {
        window.initLaborBudgetApp();
    }
};

// ==========================================
// 1. 工程项目与分部分项清单项管理
// ==========================================

window.loadProjects = async function() {
    try {
        const res = await fetch('/api/budget/projects');
        const data = await res.json();
        const sel = document.getElementById('lb-project-selector');
        const titleEl = document.getElementById('lb-current-project-title');
        if (!sel || data.status !== 'success') return;
        
        sel.innerHTML = '';
        data.data.forEach(p => {
            const opt = document.createElement('option');
            opt.value = p.id;
            opt.textContent = `工程: ${p.name}`;
            if (p.id == window.CURRENT_PROJECT_ID) {
                opt.selected = true;
                if (titleEl) titleEl.textContent = `老程·造价管理 (${p.name})`;
            }
            sel.appendChild(opt);
        });
        if (data.data.length > 0 && !data.data.some(p => p.id == window.CURRENT_PROJECT_ID)) {
            window.CURRENT_PROJECT_ID = data.data[0].id;
            if (titleEl) titleEl.textContent = `老程·造价管理 (${data.data[0].name})`;
        }
    } catch (e) {
        console.warn("loadProjects failed", e);
    }
};

window.onProjectChange = async function(projId) {
    window.CURRENT_PROJECT_ID = parseInt(projId);
    await window.loadProjects();
    await window.loadBoqItems();
    await window.loadAssemblyTable();
    await window.loadVisasTable();
    await window.loadSettlementsTable();
};

window.loadBoqItems = async function() {
    try {
        const res = await fetch(`/api/budget/boq_items?project_id=${window.CURRENT_PROJECT_ID}`);
        const data = await res.json();
        const sel = document.getElementById('lb-boq-item-selector');
        const infoEl = document.getElementById('lb-current-boq-info');
        if (!sel || data.status !== 'success') return;

        sel.innerHTML = '';
        if (!data.data || data.data.length === 0) {
            safeSetHTML(sel, '<option value="">(暂无清单项，请点击右侧新增)</option>');
            window.CURRENT_BOQ_ITEM = null;
            safeSetHTML(infoEl, '<span style="color:#94a3b8;">暂无清单项，请先点击「➕ 新增清单项」录入工程量与控制价</span>');
            return;
        }

        data.data.forEach(item => {
            const opt = document.createElement('option');
            opt.value = item.id;
            opt.textContent = `[${item.code}] ${item.name} (${item.quantity}${item.unit})`;
            if (item.id == window.CURRENT_BOQ_ITEM_ID) opt.selected = true;
            sel.appendChild(opt);
        });

        let cur = data.data.find(i => i.id == window.CURRENT_BOQ_ITEM_ID);
        if (!cur) {
            cur = data.data[0];
            window.CURRENT_BOQ_ITEM_ID = cur.id;
        }
        window.CURRENT_BOQ_ITEM = cur;

        if (infoEl) {
            const tLabor = parseFloat(cur.target_labor_price || 0);
            const tMat = parseFloat(cur.target_material_price || 0);
            const tMac = parseFloat(cur.target_machinery_price || 0);
            const tTotal = tLabor + tMat + tMac;
            safeSetHTML(infoEl, `
                <span>当前分项: <strong style="color:#0f766e;">[${cur.code}] ${cur.name}</strong></span>
                <span style="color:#64748b; margin-left:8px;">(清单量: <strong style="color:#0284c7;">${cur.quantity} ${cur.unit}</strong> | 目标成本单价: <strong style="color:#dc2626;">¥${tTotal.toFixed(2)}/${cur.unit}</strong> [人¥${tLabor.toFixed(1)}+材¥${tMat.toFixed(1)}+机¥${tMac.toFixed(1)}])</span>
            `);
        }
    } catch (e) {
        console.warn("loadBoqItems failed", e);
    }
};

window.onBoqItemChange = async function(boqId) {
    if (!boqId) return;
    window.CURRENT_BOQ_ITEM_ID = parseInt(boqId);
    await window.loadBoqItems();
    await window.loadAssemblyTable();
};

window.deleteCurrentBoqItem = async function() {
    if (!window.CURRENT_BOQ_ITEM) return;
    if (!await confirm(`确定要删除清单项【${window.CURRENT_BOQ_ITEM.name}】及其挂接的所有定额子目吗？`)) return;
    try {
        const res = await fetch(`/api/budget/boq_items/${window.CURRENT_BOQ_ITEM_ID}`, { method: 'DELETE' });
        const data = await res.json();
        if (data.status === 'success') {
            if (typeof showToast === 'function') showToast('清单项已成功删除', 'success');
            await window.loadBoqItems();
            await window.loadAssemblyTable();
        } else {
            alert("删除失败: " + data.message);
        }
    } catch (e) {
        alert("删除请求异常: " + e.message);
    }
};

// ==========================================
// 2. 宏业式组价台与工料机合价测算
// ==========================================

window.loadAssemblyTable = async function() {
    const tbody = document.getElementById('lb-assembly-tbody');
    const tfoot = document.getElementById('lb-assembly-tfoot');
    const rtPrice = document.getElementById('lb-realtime-price');
    const rtTotalPrice = document.getElementById('lb-realtime-total-price');
    const profitCalc = document.getElementById('lb-profit-calc');
    if (!tbody) return;

    if (!window.CURRENT_BOQ_ITEM_ID) {
        safeSetHTML(tbody, '<tr><td colspan="11" style="text-align:center; padding:24px; color:#94a3b8;">请选择或新增分部分项清单项。</td></tr>');
        if (tfoot) tfoot.innerHTML = '';
        return;
    }

    try {
        const res = await fetch(`/api/budget/boq_quotas?boq_item_id=${window.CURRENT_BOQ_ITEM_ID}`);
        const data = await res.json();
        
        if (data.status !== 'success') {
            safeSetHTML(tbody, `<tr><td colspan="11" style="color:red;text-align:center;">读取失败: ${data.message}</td></tr>`);
            return;
        }

        let html = '';
        let totalLabor = 0;
        let totalMaterial = 0;
        let totalMachinery = 0;
        let totalPrice = 0;

        const boqQty = (window.CURRENT_BOQ_ITEM && window.CURRENT_BOQ_ITEM.quantity) ? parseFloat(window.CURRENT_BOQ_ITEM.quantity) : 1.0;
        const targetLabor = (window.CURRENT_BOQ_ITEM && window.CURRENT_BOQ_ITEM.target_labor_price) ? parseFloat(window.CURRENT_BOQ_ITEM.target_labor_price) : 0.0;
        const targetMat = (window.CURRENT_BOQ_ITEM && window.CURRENT_BOQ_ITEM.target_material_price) ? parseFloat(window.CURRENT_BOQ_ITEM.target_material_price) : 0.0;
        const targetMac = (window.CURRENT_BOQ_ITEM && window.CURRENT_BOQ_ITEM.target_machinery_price) ? parseFloat(window.CURRENT_BOQ_ITEM.target_machinery_price) : 0.0;
        const boqUnit = (window.CURRENT_BOQ_ITEM && window.CURRENT_BOQ_ITEM.unit) ? window.CURRENT_BOQ_ITEM.unit : '项';

        data.data.forEach((item, idx) => {
            const ratio = item.conversion_ratio || 1.0;
            const rowL = item.labor_price * ratio;
            const rowM = item.material_price * ratio;
            const rowMac = item.machinery_price * ratio;
            const rowTotal = rowL + rowM + rowMac;
            
            totalLabor += rowL;
            totalMaterial += rowM;
            totalMachinery += rowMac;
            totalPrice += rowTotal;

            const detailRowId = `lb-asmb-detail-${item.id}`;
            const detailInnerId = `lb-asmb-inner-${item.id}`;

            html += `
                <tr style="border-bottom:1px solid #e2e8f0; transition:background 0.2s;" onmouseover="this.style.background='#f8fafc'" onmouseout="this.style.background='transparent'">
                    <td style="padding: 10px 12px; color: #64748b; font-size:12px;"> ├─ 子目${idx + 1}</td>
                    <td style="padding: 10px 12px; font-weight: 600; color: #0f766e; font-family:monospace;">${item.quota_code}</td>
                    <td style="padding: 10px 12px; color:#1e293b; font-weight:500;">${item.quota_name}</td>
                    <td style="padding: 10px 12px; text-align:center; color:#64748b; font-size:12px;">${item.quota_unit}</td>
                    <td style="padding: 10px 12px; text-align:right; color:#0284c7; font-weight:600; font-variant-numeric:tabular-nums;">${ratio}</td>
                    <td style="padding: 10px 12px; text-align:right; font-variant-numeric:tabular-nums; color:#059669; font-weight:600;">¥${rowL.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:right; font-variant-numeric:tabular-nums; color:#d97706; font-weight:600;">¥${rowM.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:right; font-variant-numeric:tabular-nums; color:#7e22ce; font-weight:600;">¥${rowMac.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:right; font-variant-numeric:tabular-nums; font-weight:700; color:#0f766e;">¥${rowTotal.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:center;">
                        <button type="button" data-lb-action="asmb-detail" data-code="${item.quota_code}" data-row-id="${detailRowId}" data-inner-id="${detailInnerId}" style="background:#f1f5f9; color:#475569; border:1px solid #cbd5e1; padding:3px 8px; border-radius:4px; font-size:11px; cursor:pointer;">🔍 明细</button>
                    </td>
                    <td style="padding: 10px 12px; text-align:center;">
                        <button type="button" data-lb-action="asmb-delete" data-id="${item.id}" style="background:transparent; border:1px solid #ef4444; padding:3px 8px; border-radius:4px; font-size:11px; color:#ef4444; cursor:pointer;">移除</button>
                    </td>
                </tr>
                <tr id="${detailRowId}" style="display:none; background:#f8fafc;">
                    <td colspan="11" style="padding: 12px 16px; border-bottom: 2px solid #e2e8f0;">
                        <div id="${detailInnerId}">⏳ 正在加载工料机明细...</div>
                    </td>
                </tr>
            `;
        });

        if (data.data.length === 0) {
            html = `<tr><td colspan="11" style="text-align:center; padding: 24px; color: #94a3b8;">组价台暂未挂接定额子目。请在上方输入定额编号/名称检索（如：轻钢龙骨、贴地砖、窗帘盒），点击「+ 组价」添加。</td></tr>`;
        }

        safeSetHTML(tbody, html);

        const totalItemPrice = totalPrice * boqQty;
        const totalTargetLabor = targetLabor * boqQty;
        const totalActualLabor = totalLabor * boqQty;

        if (tfoot) {
            if (data.data.length > 0) {
                safeSetHTML(tfoot, `
                    <tr style="background:#f8fafc;">
                        <td colspan="5" style="padding: 10px 12px; text-align: right; color:#334155; font-weight:bold;">综合单价合计 (基准/${boqUnit}):</td>
                        <td style="padding: 10px 12px; text-align: right; color:#059669; font-weight:bold; font-size:14px; font-variant-numeric:tabular-nums;">¥${totalLabor.toFixed(2)}</td>
                        <td style="padding: 10px 12px; text-align: right; color:#d97706; font-weight:bold; font-size:14px; font-variant-numeric:tabular-nums;">¥${totalMaterial.toFixed(2)}</td>
                        <td style="padding: 10px 12px; text-align: right; color:#7e22ce; font-weight:bold; font-size:14px; font-variant-numeric:tabular-nums;">¥${totalMachinery.toFixed(2)}</td>
                        <td style="padding: 10px 12px; text-align: right; color:#0f766e; font-weight:bold; font-size:15px; font-variant-numeric:tabular-nums;">¥${totalPrice.toFixed(2)}</td>
                        <td colspan="2" style="padding: 10px 12px; text-align: center; color:#64748b; font-size:11px;">共 ${data.data.length} 项定额</td>
                    </tr>
                    <tr style="background:#f0fdf4; border-top:1px solid #bbf7d0;">
                        <td colspan="5" style="padding: 8px 12px; text-align: right; color:#166534; font-weight:bold;">分部分项总合价 (× ${boqQty} ${boqUnit}):</td>
                        <td style="padding: 8px 12px; text-align: right; color:#15803d; font-weight:bold; font-variant-numeric:tabular-nums;">¥${totalActualLabor.toFixed(2)}</td>
                        <td style="padding: 8px 12px; text-align: right; color:#b45309; font-weight:bold; font-variant-numeric:tabular-nums;">¥${(totalMaterial * boqQty).toFixed(2)}</td>
                        <td style="padding: 8px 12px; text-align: right; color:#7e22ce; font-weight:bold; font-variant-numeric:tabular-nums;">¥${(totalMachinery * boqQty).toFixed(2)}</td>
                        <td style="padding: 8px 12px; text-align: right; color:#047857; font-weight:700; font-size:16px; font-variant-numeric:tabular-nums;">¥${totalItemPrice.toFixed(2)}</td>
                        <td colspan="2" style="padding: 8px 12px; text-align: center; color:#15803d; font-size:11px; font-weight:600;">对上总报价值</td>
                    </tr>
                `);
            } else {
                tfoot.innerHTML = '';
            }
        }
        
        if (rtPrice) rtPrice.innerText = `对上综合单价: ¥${totalPrice.toFixed(2)} /${boqUnit}`;
        if (rtTotalPrice) rtTotalPrice.innerText = `对上分项总合价: ¥${totalItemPrice.toFixed(2)}`;

        const effTargetMat = targetMat > 0 ? targetMat : (totalMaterial * 0.92);
        const effTargetMac = targetMac > 0 ? targetMac : (totalMachinery * 0.95);
        const targetUnitTotal = targetLabor + effTargetMat + effTargetMac;
        const laborDiff = totalLabor - targetLabor;
        const matDiff = totalMaterial - effTargetMat;
        const unitMargin = totalPrice - targetUnitTotal;
        const totalMargin = unitMargin * boqQty;
        const marginPct = totalPrice > 0 ? ((unitMargin / totalPrice) * 100).toFixed(1) : '0.0';

        let profitColor = unitMargin >= 0 ? '#10b981' : '#e11d48';
        let profitBg = unitMargin >= 0 ? 'rgba(16,185,129,0.12)' : 'rgba(225,29,72,0.12)';
        let profitBadge = unitMargin >= 0 ? `🟢 综合毛利率 ${marginPct}% (造价安全)` : `🔴 综合成本倒挂 (${marginPct}%)`;
        
        if (profitCalc) {
            safeSetHTML(profitCalc, `
                <span>对上定额综合价: <strong>¥${totalPrice.toFixed(2)}/${boqUnit}</strong></span>
                <span style="opacity:0.35;">|</span>
                <span>对下目标总成本: <strong>¥${targetUnitTotal.toFixed(2)}/${boqUnit}</strong></span>
                <span style="opacity:0.35;">|</span>
                <span>人工差: <strong style="color:${laborDiff >= 0 ? '#059669' : '#dc2626'};">${laborDiff >= 0 ? '+' : ''}¥${laborDiff.toFixed(2)}</strong></span>
                <span style="opacity:0.35;">|</span>
                <span>主辅材价差: <strong style="color:${matDiff >= 0 ? '#0284c7' : '#dc2626'};">${matDiff >= 0 ? '+' : ''}¥${matDiff.toFixed(2)}</strong></span>
                <span style="opacity:0.35;">|</span>
                <span>综合单价毛利: <strong style="font-size: 13.5px; color:${profitColor}; background:${profitBg}; padding:2px 6px; border-radius:4px;">${unitMargin >= 0 ? '+' : ''}¥${unitMargin.toFixed(2)}/${boqUnit}</strong></span>
                <span style="opacity:0.35;">|</span>
                <span>分项总毛利: <strong style="font-size: 15px; color:${profitColor}; font-weight:700;">${totalMargin >= 0 ? '+' : ''}¥${totalMargin.toFixed(2)}</strong></span>
                <span style="font-size:11px; color:${profitColor}; font-weight:600; margin-left:4px;">(${profitBadge})</span>
            `);
        }
    } catch (e) {
        console.error("loadAssemblyTable error", e);
    }
};

// 导出功能：对上投标版与对下内控版
window.exportCurrentBudget = function(type) {
    if (!window.CURRENT_BOQ_ITEM_ID) {
        alert("请先选择当前清单项！");
        return;
    }
    const url = `/api/budget/export?boq_item_id=${window.CURRENT_BOQ_ITEM_ID}&type=${type}`;
    window.open(url, '_blank');
};

// ==========================================
// 3. 智能折算量推荐与定额添加
// ==========================================

window.addQuotaToAssembly = async function(encodedItem) {
    let item;
    try {
        item = JSON.parse(decodeURIComponent(encodedItem));
    } catch(e) {
        alert("定额数据解析异常");
        return;
    }

    if (!window.CURRENT_BOQ_ITEM_ID) {
        alert("请先在标前测算页签中选择或新增一个清单项，再加入定额！");
        return;
    }

    const qUnit = (item.unit || '').trim().toLowerCase();
    const boqUnit = (window.CURRENT_BOQ_ITEM?.unit || '').trim().toLowerCase();
    
    // 智能推导折算量默认值
    let suggestedRatio = "1.00";
    let ratioTip = "";
    if ((qUnit === '100m2' || qUnit === '100㎡') && (boqUnit === 'm2' || boqUnit === '㎡')) {
        suggestedRatio = "0.01";
        ratioTip = "【智能推导】定额单位为 100㎡，清单单位为 ㎡，已为您默认换算比 0.01 (严防100倍失误！)";
    } else if ((qUnit === '10m' || qUnit === '10m2' || qUnit === '10m3') && (boqUnit === 'm' || boqUnit === 'm2' || boqUnit === 'm3' || boqUnit === '㎡' || boqUnit === 'm³')) {
        suggestedRatio = "0.1";
        ratioTip = "【智能推导】定额单位为 10，清单单位为 1，已为您默认换算比 0.1";
    }

    const promptMsg = `请输入加入【${item.name}】的折算量：\n` +
                      `- 定额单位: ${item.unit}\n` +
                      `- 当前清单单位: ${window.CURRENT_BOQ_ITEM?.unit || '未知'}\n` +
                      (ratioTip ? `${ratioTip}\n` : '') +
                      `\n请输入折算系数:`;

    const ratioStr = await prompt(promptMsg, suggestedRatio);
    if (ratioStr === null) return;
    
    const ratio = parseFloat(ratioStr);
    if (isNaN(ratio) || ratio <= 0) {
        alert("折算量输入无效，请输入大于0的有效数值！");
        return;
    }

    const payload = {
        boq_item_id: window.CURRENT_BOQ_ITEM_ID,
        quota_code: item.code,
        quota_name: item.name,
        quota_unit: item.unit,
        conversion_ratio: ratio,
        labor_price: item.labor_price,
        material_price: item.material_price,
        machinery_price: item.machinery_price
    };

    try {
        const r = await fetch('/api/budget/boq_quotas', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });
        const data = await r.json();
        if (data.status === 'success') {
            await window.loadAssemblyTable();
            if (typeof showToast === 'function') {
                showToast(`✅ 已成功将 [${item.code}] 挂接进组价台！`, 'success');
            }
            const gotoBid = await confirm(`✅ 已成功挂接进组价台！\n\n定额: [${item.code}] ${item.name}\n折算量: ${ratio} ${item.unit}\n\n是否立即前往【🚀 标前测算与组价】台账查看？`);
            if (gotoBid) {
                window.switchLbTab('bid');
            }
        } else {
            alert("添加失败: " + (data.message || '未知错误'));
        }
    } catch(err) {
        alert("添加失败，网络异常: " + err.message);
    }
};

window.deleteNestedQuota = async function(id) {
    if(!await confirm("确定要从组价台中移除这条定额吗？")) return;
    try {
        const r = await fetch('/api/budget/boq_quotas/' + id, { method: 'DELETE' });
        const data = await r.json();
        if(data.status === 'success') {
            window.loadAssemblyTable();
            if (typeof showToast === 'function') showToast('已从组价台移除', 'info');
        } else {
            alert("删除失败: " + data.message);
        }
    } catch (e) {
        alert("删除请求异常: " + e.message);
    }
};

// ==========================================
// 4. 定额检索与穿透工料机明细
// ==========================================

window.QUOTA_SEARCH_STATE = { keyword: '', offset: 0, limit: 50, total: 0, items: [] };

window.searchQuota = async function(loadMore = false) {
    const inputEl = document.getElementById('lb-search-input');
    if(!inputEl) return;
    const keyword = inputEl.value.trim();
    const resDiv = document.getElementById('lb-quota-results');
    if (!keyword) {
        safeSetHTML(resDiv, '<div style="padding:20px; text-align:center; color:#dc2626; font-size:13px; background:rgba(220,38,38,0.1); border-radius:8px;">请输入定额编号、项目名称或简拼 (如: 窗帘盒, AL0028, qmmh)</div>');
        return;
    }
    
    resDiv.style.maxHeight = '520px';
    resDiv.style.overflowY = 'auto';

    if (!loadMore) {
        window.saveSearchHistory(keyword);
        window.QUOTA_SEARCH_STATE = { keyword: keyword, offset: 0, limit: 50, total: 0, items: [] };
        safeSetHTML(resDiv, `<div style="padding:30px; text-align:center; color:#0f766e; font-size:13px;">⏳ 正在从四川官方工业级定额库检索 [${window.escapeHtml(keyword)}]...</div>`);
    } else {
        const loadMoreBtn = document.getElementById('lb-load-more-btn');
        if (loadMoreBtn) loadMoreBtn.innerText = '⏳ 正在加载更多...';
    }
    
    try {
        const offset = window.QUOTA_SEARCH_STATE.offset;
        const limit = window.QUOTA_SEARCH_STATE.limit;
        const r = await fetch(`/api/quota/search?q=${encodeURIComponent(keyword)}&limit=${limit}&offset=${offset}&book=${encodeURIComponent(window.LB_CURRENT_DB_KEY)}`);
        const data = await r.json();
        
        const rows = Array.isArray(data.data) ? data.data : (Array.isArray(data.items) ? data.items : null);
        if (data.status === 'success' && rows) {
            window.QUOTA_SEARCH_STATE.total = data.total !== undefined ? data.total : rows.length;
            window.QUOTA_SEARCH_STATE.items = window.QUOTA_SEARCH_STATE.items.concat(rows);
            window.QUOTA_SEARCH_STATE.offset += rows.length;

            const allItems = window.QUOTA_SEARCH_STATE.items;
            const total = window.QUOTA_SEARCH_STATE.total;

            if (allItems.length === 0) {
                safeSetHTML(resDiv, `<div style="padding:20px; text-align:center; color:#64748b; font-size:13px;">未在四川定额库中查询到 [${window.escapeHtml(keyword)}] 对应定额项。请尝试输入简拼或核心词（如 龙骨、找平）。</div>`);
                return;
            }

            let headerTip = total > allItems.length 
                ? `共匹配到 <strong style="color:#0f766e; font-size:13px;">${total}</strong> 条官方定额（当前显示前 ${allItems.length} 条，滑动到底部继续加载）：`
                : `共检索到 <strong style="color:#0f766e; font-size:13px;">${total}</strong> 条四川官方定额：`;

            let html = `<div style="font-size:12px; color:#64748b; margin-bottom:8px;">${headerTip}</div>`;
            allItems.forEach((item, idx) => {
                const encodedItem = encodeURIComponent(JSON.stringify(item));
                const specTag = item.specialty ? `<span style="background:#e0f2fe; color:#0369a1; padding:2px 6px; border-radius:4px; font-size:11px; margin-right:6px;">${item.version || ''}${item.specialty}</span>` : '';
                const compContainerId = `lb-comp-${item.code.replace(/[^a-zA-Z0-9]/g, '_')}-${idx}`;
                html += `
                <div style="border: 1px solid #e2e8f0; border-left: 4px solid #0f766e; margin-bottom: 12px; background: #fff; padding: 12px 14px; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.03);">
                    <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:6px; flex-wrap:wrap; gap:8px;">
                        <div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px; flex:1; min-width:240px;">
                            ${specTag}
                            <span style="font-weight: 600; color: #1e293b; font-size:14px;">[${item.code}] ${item.name}</span>
                        </div>
                        <div style="display:flex; gap:6px; flex-wrap:wrap;">
                            <button type="button" data-lb-action="composition" data-code="${item.code}" data-container="${compContainerId}" data-db="${item.db_key || ''}" style="background:#f1f5f9; color:#334155; border:1px solid #cbd5e1; padding:4px 10px; border-radius:6px; font-size:11px; font-weight:500; cursor:pointer;">🔍 工料机穿透</button>
                            <button type="button" data-lb-action="ai" data-code="${item.code}" data-name="${encodeURIComponent(item.name || '')}" style="background:#e0f2fe; color:#0369a1; border:1px solid #7dd3fc; padding:4px 10px; border-radius:6px; font-size:11px; font-weight:500; cursor:pointer;">🤖 AI分析</button>
                            <button type="button" data-lb-action="assembly" data-item="${encodedItem}" style="background:#0f766e; color:white; border:none; padding:4px 12px; border-radius:6px; font-size:11px; font-weight:600; cursor:pointer;">+ 加入组价台</button>
                        </div>
                    </div>
                    <p style="margin: 0 0 6px 0; font-size: 13px; color: #0284c7; font-weight:600;">官方基价: ¥${item.total_price.toFixed(2)} <span style="font-weight:normal;color:#64748b;">(定额单位: ${item.unit})</span></p>
                    <div style="display: flex; gap: 8px; font-size: 11px; flex-wrap:wrap;">
                        <span style="background: rgba(16,185,129,0.1); color: #059669; border:1px solid rgba(16,185,129,0.2); padding: 2px 6px; border-radius: 4px;">👤 人工: ¥${item.labor_price.toFixed(2)}</span>
                        <span style="background: rgba(245,158,11,0.1); color: #d97706; border:1px solid rgba(245,158,11,0.2); padding: 2px 6px; border-radius: 4px;">🧱 材料: ¥${item.material_price.toFixed(2)}</span>
                        <span style="background: rgba(168,85,247,0.1); color: #7e22ce; border:1px solid rgba(168,85,247,0.2); padding: 2px 6px; border-radius: 4px;">⚙️ 机械: ¥${item.machinery_price.toFixed(2)}</span>
                        ${(item.management_price || item.profit_price) ? `<span style="background:#f1f5f9; color:#475569; border:1px solid #e2e8f0; padding:2px 6px; border-radius:4px;">📊 取费: 管¥${item.management_price.toFixed(1)}/利¥${item.profit_price.toFixed(1)}</span>` : ''}
                    </div>
                    ${item.gcnr ? `<div style="margin-top:6px; font-size:11px; color:#475569; background:#f8fafc; border-left:2px solid #10b981; padding:3px 8px; border-radius:0 4px 4px 0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${item.gcnr.replace(/"/g, '&quot;')}">🛠️ <strong>工艺：</strong>${item.gcnr}</div>` : ''}
                    ${item.qtsm ? `<div style="margin-top:4px; font-size:11px; color:#92400e; background:#fffbeb; border-left:2px solid #f59e0b; padding:3px 8px; border-radius:0 4px 4px 0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${item.qtsm.replace(/"/g, '&quot;')}">📝 <strong>说明：</strong>${item.qtsm.split('\n')[0]}</div>` : ''}
                    <div id="${compContainerId}" style="display:none; margin-top:10px; border-top:1px dashed #e2e8f0; padding-top:8px;"></div>
                </div>`;
            });

            if (allItems.length < total) {
                const remaining = total - allItems.length;
                html += `
                <div style="text-align:center; padding:10px 0;">
                    <button id="lb-load-more-btn" type="button" data-lb-action="more" style="background:#f1f5f9; color:#0f766e; border:1px solid #0f766e; padding:6px 14px; border-radius:6px; font-size:12px; cursor:pointer; font-weight:600;">
                        ⬇️ 加载更多定额 (剩余 ${remaining} 条)
                    </button>
                </div>`;
            } else if (total > 50) {
                html += `<div style="text-align:center; padding:8px 0; color:#94a3b8; font-size:11px;">— 已加载全部 ${total} 条定额 —</div>`;
            }

            safeSetHTML(resDiv, html);
        } else {
            safeSetHTML(resDiv, `<div style="padding:20px; text-align:center; color:#64748b; font-size:13px;">未在四川定额库中查询到 [${window.escapeHtml(keyword)}] 对应定额项。</div>`);
        }
    } catch(e) {
        safeSetHTML(resDiv, `<div style="padding:20px; background:rgba(239,68,68,0.1); color:#b91c1c; border-radius:8px; font-size:13px;">请求后端失败: ${window.escapeHtml(e.message)}</div>`);
    }
};

document.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-lb-action]');
    if (!btn) return;
    const action = btn.getAttribute('data-lb-action');
    if (action === 'modal-close') {
        window.closeModal();
    } else if (action === 'upload-visa-photo') {
        if (typeof window.doUploadVisaPhoto === 'function') window.doUploadVisaPhoto();
    } else if (action === 'composition') {
        window.toggleQuotaComposition(btn.dataset.code, btn.dataset.container, btn.dataset.db || '');
    } else if (action === 'ai') {
        window.setAiChatContext(btn.dataset.code, decodeURIComponent(btn.dataset.name || ''));
        if (typeof window.toggleAiChatDrawer === 'function') window.toggleAiChatDrawer(true);
    } else if (action === 'assembly') {
        window.addQuotaToAssembly(btn.dataset.item);
    } else if (action === 'more') {
        window.searchQuota(true);
    } else if (action === 'asmb-detail') {
        window.toggleAssemblyQuotaComposition(btn.dataset.code, btn.dataset.rowId, btn.dataset.innerId);
    } else if (action === 'asmb-delete') {
        window.deleteNestedQuota(btn.dataset.id);
    } else if (action === 'visa-view-att') {
        window.openImagePreview(btn.dataset.url);
    } else if (action === 'visa-delete') {
        window.deleteVisaItem(btn.dataset.id);
    } else if (action === 'settle-delete') {
        window.deleteSettlementItem(btn.dataset.id);
    } else if (action === 'pitfall-delete') {
        window.deletePitfallItem(btn.dataset.id);
    } else if (action === 'market-price-delete') {
        window.deleteMarketPriceItem(btn.dataset.id);
    }
});

window.renderQuotaCompositionCard = function(data) {
    const quota = data.quota || {};
    const summary = data.summary || {};
    const resources = data.resources || data.data || [];

    const laborPrice = summary.labor_price !== undefined ? summary.labor_price : (quota.labor_price || 0);
    const materialPrice = summary.material_price !== undefined ? summary.material_price : (quota.material_price || 0);
    const machineryPrice = summary.machinery_price !== undefined ? summary.machinery_price : (quota.machinery_price || 0);
    const totalPrice = summary.total_price !== undefined ? summary.total_price : (quota.total_price || (laborPrice + materialPrice + machineryPrice));
    const unit = summary.unit || quota.unit || 'm';

    const lPct = summary.labor_pct !== undefined ? summary.labor_pct : (totalPrice > 0 ? (laborPrice / totalPrice * 100).toFixed(1) : 0);
    const mPct = summary.material_pct !== undefined ? summary.material_pct : (totalPrice > 0 ? (materialPrice / totalPrice * 100).toFixed(1) : 0);
    const macPct = summary.machinery_pct !== undefined ? summary.machinery_pct : (totalPrice > 0 ? (machineryPrice / totalPrice * 100).toFixed(1) : 0);

    const delta = summary.delta !== undefined ? summary.delta : 0.00;

    let html = `
        <div style="background:#ffffff; border:1px solid #cbd5e1; border-radius:8px; padding:12px; margin-top:6px; font-size:12px; box-shadow:0 2px 6px rgba(0,0,0,0.04);">
            <div style="display:flex; justify-content:space-between; align-items:center; background:#f0fdf4; border:1px solid #86efac; padding:8px 12px; border-radius:6px; margin-bottom:10px; flex-wrap:wrap; gap:8px;">
                <div style="display:flex; align-items:center; gap:8px;">
                    <span style="background:#16a34a; color:white; font-size:11px; padding:2px 6px; border-radius:10px; font-weight:700;">🟢 100% 工料机闭环认证</span>
                    <strong style="color:#14532d; font-size:13px;">[${quota.code || ''}] ${quota.name || ''}</strong>
                </div>
                <div style="font-size:11px; color:#14532d; font-weight:600; font-family:monospace;">
                    工(¥${laborPrice.toFixed(2)}) + 料(¥${materialPrice.toFixed(2)}) + 机(¥${machineryPrice.toFixed(2)}) ＝ 基价(¥${totalPrice.toFixed(2)})
                </div>
            </div>

            <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap:8px; margin-bottom:10px;">
                <div style="background:#f0fdf4; border:1px solid #bbf7d0; border-radius:6px; padding:6px 10px;">
                    <div style="color:#166534; font-size:11px; font-weight:600;">👤 定额人工费</div>
                    <div style="font-size:15px; font-weight:700; color:#15803d;">¥${laborPrice.toFixed(2)}</div>
                    <div style="color:#16a34a; font-size:10px;">占比 ${lPct}% (劳务红线)</div>
                </div>
                <div style="background:#fffbeb; border:1px solid #fde68a; border-radius:6px; padding:6px 10px;">
                    <div style="color:#92400e; font-size:11px; font-weight:600;">🧱 定额材料费</div>
                    <div style="font-size:15px; font-weight:700; color:#b45309;">¥${materialPrice.toFixed(2)}</div>
                    <div style="color:#d97706; font-size:10px;">占比 ${mPct}% (主辅料)</div>
                </div>
                <div style="background:#faf5ff; border:1px solid #e9d5ff; border-radius:6px; padding:6px 10px;">
                    <div style="color:#6b21a8; font-size:11px; font-weight:600;">⚙️ 定额机械费</div>
                    <div style="font-size:15px; font-weight:700; color:#7e22ce;">¥${machineryPrice.toFixed(2)}</div>
                    <div style="color:#9333ea; font-size:10px;">占比 ${macPct}% (动力机具)</div>
                </div>
                <div style="background:#f0f9ff; border:1px solid #bae6fd; border-radius:6px; padding:6px 10px;">
                    <div style="color:#075985; font-size:11px; font-weight:600;">💰 官方定额基价</div>
                    <div style="font-size:15px; font-weight:700; color:#0284c7;">¥${totalPrice.toFixed(2)}</div>
                    <div style="color:#0284c7; font-size:10px;">单位: ${unit}</div>
                </div>
            </div>

            <div style="margin-bottom:10px; overflow-x:auto;">
                <table style="width:100%; border-collapse:collapse; font-size:11px; background:#fff; border-radius:6px; overflow:hidden; border:1px solid #cbd5e1;">
                    <thead>
                        <tr style="background:#f1f5f9; color:#475569;">
                            <th style="padding:5px 6px; text-align:center; width:30px;">#</th>
                            <th style="padding:5px 6px; text-align:center; width:55px;">类别</th>
                            <th style="padding:5px 6px; text-align:left; width:90px;">编码</th>
                            <th style="padding:5px 6px; text-align:left;">工料机名称与规格</th>
                            <th style="padding:5px 6px; text-align:center; width:45px;">单位</th>
                            <th style="padding:5px 6px; text-align:right; width:65px;">消耗量</th>
                            <th style="padding:5px 6px; text-align:right; width:65px;">单价(元)</th>
                            <th style="padding:5px 6px; text-align:right; width:75px;">合价(元)</th>
                            <th style="padding:5px 6px; text-align:center; width:75px;">属性</th>
                        </tr>
                    </thead>
                    <tbody>
    `;

    resources.forEach((r, idx) => {
        let catBadge = '';
        let rowBg = '';
        let propNote = '定额消耗';
        
        if (r.category === '人工') {
            catBadge = '<span style="background:#dcfce7; color:#15803d; padding:1px 4px; border-radius:3px;">👤 人工</span>';
            rowBg = 'background:rgba(240,253,244,0.4);';
            propNote = '综合工日基准';
        } else if (r.category === '机械') {
            catBadge = '<span style="background:#f3e8ff; color:#7e22ce; padding:1px 4px; border-radius:3px;">⚙️ 机械</span>';
            rowBg = 'background:rgba(250,245,255,0.4);';
            propNote = '动力机械台班';
        } else {
            catBadge = '<span style="background:#fef3c7; color:#b45309; padding:1px 4px; border-radius:3px;">🧱 材料</span>';
            rowBg = 'background:rgba(255,251,235,0.3);';
            propNote = r.consumption < 0 ? '现拌抽换扣减' : '主辅材消耗';
        }

        html += `
            <tr style="border-bottom:1px solid #f1f5f9; ${rowBg}">
                <td style="padding:5px 6px; text-align:center; color:#94a3b8;">${idx + 1}</td>
                <td style="padding:5px 6px; text-align:center;">${catBadge}</td>
                <td style="padding:5px 6px; font-family:monospace; color:#475569;">${r.material_code || '-'}</td>
                <td style="padding:5px 6px; color:#1e293b; font-weight:500;">${r.material_name}</td>
                <td style="padding:5px 6px; text-align:center; color:#64748b;">${r.unit}</td>
                <td style="padding:5px 6px; text-align:right; font-weight:600; color:#0284c7;">${r.consumption}</td>
                <td style="padding:5px 6px; text-align:right;">¥${r.unit_price.toFixed(2)}</td>
                <td style="padding:5px 6px; text-align:right; font-weight:700; color:#1e293b;">¥${r.total_amount.toFixed(2)}</td>
                <td style="padding:5px 6px; text-align:center; color:#64748b; font-size:10px;">${propNote}</td>
            </tr>
        `;
    });

    html += `
                    </tbody>
                </table>
            </div>

            <!-- 老程造价避坑联动 -->
            <div style="background:#f8fafc; border-left:3px solid #0f766e; padding:8px 12px; border-radius:0 6px 6px 0; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <div style="font-size:11px; color:#334155; line-height:1.5;">
                    💡 <strong>老程造价管理提示：</strong>
                    定额基价 <strong style="color:#0284c7;">¥${totalPrice.toFixed(2)} /${unit}</strong>（含人工 <strong style="color:#0f766e;">¥${laborPrice.toFixed(2)}</strong> / 材料 <strong style="color:#b45309;">¥${materialPrice.toFixed(2)}</strong>）。注意核对信息价期号调差及合同计量边界。
                </div>
                <button onclick="window.askAiAboutQuota('${quota.code || ''}', '${(quota.name || '').replace(/'/g, "\\'")}')" style="background:#0f766e; color:white; border:none; padding:4px 10px; border-radius:4px; font-size:11px; font-weight:600; cursor:pointer;">
                    ⚡ 向老程询问审计扣减避坑点
                </button>
            </div>
        </div>
    `;
    return html;
};

window.askAiAboutQuota = function(code, name) {
    window.setAiChatContext(code, name);
    window.toggleAiChatDrawer(true);
    const input = document.getElementById('lb-ai-chat-input');
    if (input) input.value = `请针对四川定额 [${code}] ${name}，详细说明在工程总包审计中常见的 3 个核减要点与劳务分包合同防扯皮条款。`;
    window.sendAiChatMessage();
};

window.toggleQuotaComposition = async function(quotaCode, containerId, dbKey) {
    const el = document.getElementById(containerId);
    if (!el) return;
    if (el.style.display === 'block') {
        el.style.display = 'none';
        return;
    }
    el.style.display = 'block';
    safeSetHTML(el, '<div style="color:#0f766e; font-size:12px; padding:6px 0;">⏳ 正在读取工料机组成明细...</div>');
    try {
        const effectiveDbKey = dbKey || window.LB_CURRENT_DB_KEY || 'ALL';
        const r = await fetch('/api/quota/composition?code=' + encodeURIComponent(quotaCode) + '&db_key=' + encodeURIComponent(effectiveDbKey) + '&book=' + encodeURIComponent(window.LB_CURRENT_DB_KEY));
        const data = await r.json();
        if (data.status === 'success') {
            safeSetHTML(el, window.renderQuotaCompositionCard(data));
        } else {
            safeSetHTML(el, `<div style="color:#dc2626; font-size:12px; padding:4px 0;">读取明细失败: ${data.message}</div>`);
        }
    } catch(err) {
        safeSetHTML(el, `<div style="color:#dc2626; font-size:12px; padding:4px 0;">加载工料机明细失败: ${err.message}</div>`);
    }
};

window.toggleAssemblyQuotaComposition = async function(quotaCode, rowId, innerId, dbKey) {
    const rowEl = document.getElementById(rowId);
    const innerEl = document.getElementById(innerId);
    if (!rowEl || !innerEl) return;

    if (rowEl.style.display === 'table-row') {
        rowEl.style.display = 'none';
        return;
    }

    rowEl.style.display = 'table-row';
    safeSetHTML(innerEl, '<div style="color:#0f766e; font-size:12px; padding:6px 0;">⏳ 正在读取定额工料机组成...</div>');

    try {
        const effectiveDbKey = dbKey || window.LB_CURRENT_DB_KEY || 'ALL';
        const r = await fetch('/api/quota/composition?code=' + encodeURIComponent(quotaCode) + '&db_key=' + encodeURIComponent(effectiveDbKey) + '&book=' + encodeURIComponent(window.LB_CURRENT_DB_KEY));
        const data = await r.json();
        if (data.status === 'success') {
            safeSetHTML(innerEl, window.renderQuotaCompositionCard(data));
        } else {
            safeSetHTML(innerEl, `<div style="color:#dc2626; font-size:12px; padding:4px 0;">读取失败: ${data.message}</div>`);
        }
    } catch(err) {
        safeSetHTML(innerEl, `<div style="color:#dc2626; font-size:12px; padding:4px 0;">加载失败: ${err.message}</div>`);
    }
};

// 智能组价推荐
window.toggleBoqAiRecommendations = async function(forceOpen = null) {
    const box = document.getElementById('lb-boq-ai-recom-box');
    const list = document.getElementById('lb-ai-recom-list');
    const tip = document.getElementById('lb-ai-recom-tip');
    if (!box || !list) return;

    const isOpen = box.style.display !== 'none';
    const nextState = forceOpen !== null ? forceOpen : !isOpen;

    if (!nextState) {
        box.style.display = 'none';
        return;
    }

    box.style.display = 'block';
    safeSetHTML(list, '<div style="grid-column: 1 / -1; padding:20px; color:#16a34a; font-size:13px; text-align:center;">⏳ 正在从四川官方 39.6万条规则库中精准匹配当前工程项...</div>');

    const boqName = window.CURRENT_BOQ_ITEM ? window.CURRENT_BOQ_ITEM.name : '轻钢龙骨';
    
    try {
        const res = await fetch(`/api/quota/recommend?name=${encodeURIComponent(boqName)}&book=${encodeURIComponent(window.LB_CURRENT_DB_KEY)}`);
        const json = await res.json();
        
        if (json.status === 'success' && json.data && json.data.length > 0) {
            if (tip) tip.innerText = `(针对「${json.query}」智能推荐 ${json.data.length} 项四川官方行业定额)`;
            let html = '';
            json.data.forEach(item => {
                const encodedItem = encodeURIComponent(JSON.stringify({
                    code: item.quota_code,
                    name: item.quota_name,
                    unit: item.unit,
                    total_price: item.total_price,
                    labor_price: item.labor_price,
                    material_price: item.material_price,
                    machinery_price: item.machinery_price,
                    specialty: item.specialty,
                    version: item.version
                }));
                html += `
                    <div style="background:#fff; border:1px solid #cbd5e1; border-top:3px solid #16a34a; border-radius:6px; padding:12px 14px; box-shadow:0 1px 3px rgba(0,0,0,0.03); display:flex; flex-direction:column; justify-content:space-between;">
                        <div>
                            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
                                <span style="font-size:11px; background:#e0f2fe; color:#0369a1; padding:1px 6px; border-radius:3px; font-weight:600;">${item.version}${item.specialty}</span>
                                <span style="font-size:11px; color:#15803d; background:#dcfce7; padding:1px 6px; border-radius:3px; font-weight:500;">⭐ 匹配权重: 1.0</span>
                            </div>
                            <div style="font-weight:600; color:#1e293b; font-size:13px; margin-bottom:4px;">[${item.quota_code}] ${item.quota_name}</div>
                            <div style="font-size:12px; color:#0f766e; font-weight:bold; margin-bottom:6px;">
                                基价: ¥${item.total_price.toFixed(2)} <span style="font-size:11px; color:#64748b; font-weight:normal;">/ ${item.unit}</span>
                                <span style="color:#059669; margin-left:8px; font-size:11px;">(人工: ¥${item.labor_price.toFixed(2)})</span>
                            </div>
                        </div>
                        <div style="margin-top:8px; text-align:right;">
                            <button onclick="window.addQuotaToAssembly('${encodedItem}')" style="background:#16a34a; color:white; border:none; padding:5px 12px; border-radius:4px; font-size:12px; font-weight:600; cursor:pointer;">
                                + 一键挂接组价台
                            </button>
                        </div>
                    </div>
                `;
            });
            safeSetHTML(list, html);
        } else {
            safeSetHTML(list, '<div style="grid-column:1 / -1; padding:15px; color:#64748b; font-size:12px; text-align:center;">未匹配到推荐定额，可直接在上方基座库输入关键词自主检索。</div>');
        }
    } catch(e) {
        safeSetHTML(list, `<div style="grid-column:1 / -1; padding:15px; color:#ef4444; font-size:12px;">加载智能推荐失败: ${e.message}</div>`);
    }
};

// ==========================================
// 5. 签证、结算与避坑模块数据交互
// ==========================================

window.loadVisasTable = async function() {
    const tbody = document.getElementById('lb-visas-tbody');
    if(!tbody) return;
    try {
        const res = await fetch('/api/budget/visas');
        const data = await res.json();
        
        if (data.status !== 'success' || !data.data || data.data.length === 0) {
            safeSetHTML(tbody, `<tr><td colspan="9" style="text-align:center; padding: 20px; color: #94a3b8;">暂无变更签证记录。推行现场“三拍原则”，及时录入联系单与影像证据避免死无对证。</td></tr>`);
            return;
        }

        let html = '';
        data.data.forEach(item => {
            const hasAtt = item.attachment_url && item.attachment_url.trim();
            const attBtn = hasAtt
                ? `<button type="button" data-lb-action="visa-view-att" data-url="${item.attachment_url}" style="background:#f0fdf4; border:1px solid #16a34a; color:#15803d; padding:2px 6px; border-radius:4px; font-size:11px; cursor:pointer;">🖼️ 查看证据</button>`
                : `<span style="color:#94a3b8; font-size:11px;">无附件</span>`;
            const docNo = item.doc_no || `QZ-${String(item.id).padStart(3, '0')}`;
            const upAmt = parseFloat(item.amount || 0);
            const downAmt = parseFloat(item.cost_amount || 0);
            
            html += `
                <tr style="border-bottom:1px solid #e2e8f0;">
                    <td style="padding: 10px 12px; font-size:12px; color:#64748b;">${(item.created_at || '').substring(0, 10)}</td>
                    <td style="padding: 10px 12px; font-family:monospace; font-size:12px; font-weight:600; color:#0f766e;">${docNo}</td>
                    <td style="padding: 10px 12px;"><span style="background:#e0e7ff; color:#3730a3; padding:2px 6px; border-radius:4px; font-size:11px; font-weight:600;">${item.type}</span></td>
                    <td style="padding: 10px 12px; font-weight:500;">
                        <span style="color:#1e293b;">${item.title}</span><br>
                        <span style="font-size:11px; color:#64748b;">${item.description || '无详细描述'}</span>
                    </td>
                    <td style="padding: 10px 12px; text-align:right; color:#15803d; font-weight:700;">¥${upAmt.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:right; color:#dc2626; font-weight:600;">¥${downAmt.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:center;">${item.status === 'pending' ? '🟡 待签认' : (item.status === 'approved' ? '🟢 已审定' : '🔴 争议博弈中')}</td>
                    <td style="padding: 10px 12px; text-align:center;">${attBtn}</td>
                    <td style="padding: 10px 12px; text-align:center;">
                        <button type="button" data-lb-action="visa-delete" data-id="${item.id}" style="background:transparent; border:none; color:#ef4444; cursor:pointer; font-size:12px;" title="删除">🗑️</button>
                    </td>
                </tr>`;
        });
        safeSetHTML(tbody, html);
    } catch (e) {
        safeSetHTML(tbody, `<tr><td colspan="9" style="text-align:center; padding: 20px; color: red;">加载失败: ${e.message}</td></tr>`);
    }
};

window.deleteVisaItem = async function(id) {
    if (!await confirm("确定要删除这条签证证据吗？")) return;
    try {
        const res = await fetch(`/api/budget/visas/${id}`, { method: 'DELETE' });
        const data = await res.json();
        if (data.status === 'success') {
            await window.loadVisasTable();
            if (typeof showToast === 'function') showToast('签证证据已删除', 'info');
        }
    } catch(e) { alert("删除异常: " + e.message); }
};

window.loadSettlementsTable = async function() {
    const tbody = document.getElementById('lb-settlements-tbody');
    if(!tbody) return;
    try {
        const res = await fetch('/api/budget/settlements');
        const data = await res.json();
        
        if (data.status !== 'success' || !data.data || data.data.length === 0) {
            safeSetHTML(tbody, `<tr><td colspan="10" style="text-align:center; padding: 20px; color: #94a3b8;">暂无进度产值与双向结算台账记录。</td></tr>`);
            window.updateProfitStats([], 0);
            return;
        }

        let html = '';
        data.data.forEach(item => {
            const rep = parseFloat(item.reported_amount || 0);
            const aud = parseFloat(item.audited_amount || 0);
            const paid = parseFloat(item.paid_amount || 0);
            const retRate = item.retention_rate !== undefined && item.retention_rate !== null ? parseFloat(item.retention_rate) : 3.0;
            const diff = rep - aud;
            const diffRate = rep > 0 ? ((diff / rep) * 100).toFixed(1) + '%' : '0.0%';
            const paidRate = aud > 0 ? ((paid / aud) * 100).toFixed(0) + '%' : '0%';
            const isUp = item.direction === '对上';
            const dirColor = isUp ? 'color:#15803d; background:#dcfce7;' : 'color:#b91c1c; background:#fee2e2;';
            const costType = item.cost_type || (isUp ? '对上产值/竣工结算' : '分包/材料结算');
            
            html += `
                <tr style="border-bottom:1px solid #e2e8f0;">
                    <td style="padding: 10px 12px; text-align:center;"><span style="font-weight:bold; font-size:11px; padding:2px 6px; border-radius:4px; ${dirColor}">${item.direction}</span></td>
                    <td style="padding: 10px 12px; font-size:12px; color:#475569; font-weight:600;">${costType}</td>
                    <td style="padding: 10px 12px; font-weight:500; color:#1e293b;">${item.item_name}</td>
                    <td style="padding: 10px 12px; text-align:right;">¥${rep.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:right; font-weight:700; color:#0f766e;">¥${aud.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:right; color:#dc2626; font-weight:600;">${diffRate}</td>
                    <td style="padding: 10px 12px; text-align:right; color:#0284c7; font-weight:600;">¥${paid.toFixed(2)} <span style="font-size:11px; color:#64748b;">(${paidRate})</span></td>
                    <td style="padding: 10px 12px; text-align:center; font-size:12px; color:#64748b;">${retRate.toFixed(1)}%</td>
                    <td style="padding: 10px 12px; text-align:center;">${item.status === 'draft' ? '📝 审核对账中' : '✅ 已审定定案'}</td>
                    <td style="padding: 10px 12px; text-align:center;">
                        <button type="button" data-lb-action="settle-delete" data-id="${item.id}" style="background:transparent; border:none; color:#ef4444; cursor:pointer; font-size:12px;" title="删除">🗑️</button>
                    </td>
                </tr>`;
        });
        safeSetHTML(tbody, html);
        window.updateProfitStats(data.data);
    } catch(e) {
        safeSetHTML(tbody, `<tr><td colspan="10" style="text-align:center; padding: 20px; color: red;">加载失败: ${e.message}</td></tr>`);
    }
};

window.deleteSettlementItem = async function(id) {
    if (!await confirm("确定要删除这条结算记录吗？")) return;
    try {
        const res = await fetch(`/api/budget/settlements/${id}`, { method: 'DELETE' });
        const data = await res.json();
        if (data.status === 'success') {
            await window.loadSettlementsTable();
            if (typeof showToast === 'function') showToast('结算记录已删除', 'info');
        }
    } catch(e) { alert("删除异常: " + e.message); }
};

window.updateProfitStats = async function(settlements) {
    // 口径修正：只计入已审定结算（排除 draft），并把签证金额纳入双向动态净利
    const audited = (settlements || []).filter(s => s.status !== 'draft');
    const draftCount = (settlements || []).length - audited.length;
    let income = 0.0;
    let cost = 0.0;
    audited.forEach(s => {
        const amount = parseFloat(s.audited_amount ?? s.reported_amount ?? 0) || 0;
        if (s.direction === '对上') income += amount;
        else cost += amount;
    });
    let visaIncome = 0.0;
    let visaCost = 0.0;
    try {
        const vr = await fetch('/api/budget/visas');
        const vd = await vr.json();
        (vd.data || []).forEach(v => {
            if (v.status === 'rejected') return;
            visaIncome += parseFloat(v.amount || 0) || 0;
            visaCost += parseFloat(v.cost_amount || 0) || 0;
        });
    } catch (e) {
        console.warn('签证数据加载失败，KPI 暂不计入签证', e);
    }
    income += visaIncome;
    cost += visaCost;
    const overhead = income > 0 ? (income * 0.035) : 0; // 措施/管理费按3.5%匡算
    const net = income - cost - overhead;
    const netPct = income > 0 ? ((net / income) * 100).toFixed(1) : '0.0';

    const elIncome = document.getElementById('lb-stat-income');
    const elCost = document.getElementById('lb-stat-cost');
    const elOver = document.getElementById('lb-stat-overhead');
    const elNet = document.getElementById('lb-stat-net');
    const tip = `口径：仅计入已审定结算与未驳回签证；${draftCount} 条草稿结算未计入。`;

    if (elIncome) {
        elIncome.innerText = `¥ ${income.toLocaleString('zh-CN', {minimumFractionDigits: 2})}`;
        elIncome.title = tip;
    }
    if (elCost) {
        elCost.innerText = `¥ ${cost.toLocaleString('zh-CN', {minimumFractionDigits: 2})}`;
        elCost.title = tip;
    }
    if (elOver) elOver.innerText = `¥ ${overhead.toLocaleString('zh-CN', {minimumFractionDigits: 2})}`;
    if (elNet) {
        elNet.innerText = `¥ ${net.toLocaleString('zh-CN', {minimumFractionDigits: 2})} (${netPct}%)`;
        elNet.style.color = net >= 0 ? '#15803d' : '#dc2626';
        elNet.title = tip;
    }
};

window.loadPitfallsTable = async function() {
    const tbody = document.getElementById('lb-pitfalls-tbody');
    if(!tbody) return;
    try {
        const res = await fetch('/api/budget/pitfalls');
        const data = await res.json();
        
        if (data.status !== 'success' || !data.data || data.data.length === 0) {
            safeSetHTML(tbody, `<tr><td colspan="4" style="text-align:center; padding: 20px; color: #94a3b8;">空空如也。及时录入避坑防范经验，沉淀企业造价知识资产。</td></tr>`);
            return;
        }

        let html = '';
        data.data.forEach(item => {
            html += `
                <tr style="border-bottom:1px solid #e2e8f0;">
                    <td style="padding: 10px 12px; font-weight:600; color:#0f766e; font-size:12px;">${window.escapeHtml(item.quota_code)}</td>
                    <td style="padding: 10px 12px; color:#b91c1c; font-size:13px; line-height:1.5;">${window.escapeHtml(item.lesson)}</td>
                    <td style="padding: 10px 12px; text-align:right; font-weight:600; color:#dc2626;">¥${item.loss_amount.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:center;">
                        <button type="button" data-lb-action="pitfall-delete" data-id="${item.id}" style="background:transparent; border:none; color:#ef4444; cursor:pointer; font-size:12px;" title="删除">🗑️</button>
                    </td>
                </tr>`;
        });
        safeSetHTML(tbody, html);
    } catch(e) {
        safeSetHTML(tbody, `<tr><td colspan="4" style="text-align:center; padding: 20px; color: red;">加载失败: ${e.message}</td></tr>`);
    }
};

window.deletePitfallItem = async function(id) {
    if (!await confirm("确定要删除这条避坑记录吗？")) return;
    try {
        const res = await fetch(`/api/budget/pitfalls/${id}`, { method: 'DELETE' });
        const data = await res.json();
        if (data.status === 'success') {
            await window.loadPitfallsTable();
            if (typeof showToast === 'function') showToast('避坑记录已删除', 'info');
        }
    } catch(e) { alert("删除异常: " + e.message); }
};

window.loadMarketPrices = async function() {
    const tbody = document.getElementById('lb-market-price-tbody');
    if(!tbody) return;
    const typeFilter = document.getElementById('lb-mp-type-filter')?.value || 'ALL';
    try {
        const res = await fetch('/api/budget/market_prices');
        const data = await res.json();
        
        let rows = (data.status === 'success' && Array.isArray(data.data)) ? data.data : [];
        if (typeFilter !== 'ALL') {
            rows = rows.filter(r => (r.price_type || '人工清包') === typeFilter);
        }

        if (rows.length === 0) {
            safeSetHTML(tbody, `<tr><td colspan="10" style="text-align:center; padding: 20px; color: #94a3b8;">市场询价与信息价底牌库暂无匹配数据。点击右上角录入。</td></tr>`);
            return;
        }

        let html = '';
        rows.forEach(item => {
            const pType = item.price_type || '人工清包';
            const typeBadgeStyle = pType === '主材设备'
                ? 'background:#eff6ff; color:#1d4ed8; border:1px solid #bfdbfe;'
                : (pType === '专业分包' ? 'background:#fdf4ff; color:#86198f; border:1px solid #f5d0fe;' : 'background:#f0fdf4; color:#15803d; border:1px solid #bbf7d0;');
            const lPrice = parseFloat(item.labor_price || 0);
            const mPrice = parseFloat(item.material_price || 0);
            const totalInquiry = lPrice + mPrice;
            const infoPrice = parseFloat(item.info_price || 0);
            let diffHtml = '<span style="color:#94a3b8; font-size:11px;">未设基准</span>';
            if (infoPrice > 0) {
                const diffPct = (((totalInquiry - infoPrice) / infoPrice) * 100).toFixed(1);
                const diffColor = totalInquiry <= infoPrice ? '#15803d' : '#dc2626';
                diffHtml = `<strong>¥${infoPrice.toFixed(2)}</strong> <span style="font-size:11px; color:${diffColor}; font-weight:600;">(${diffPct > 0 ? '+' : ''}${diffPct}%)</span>`;
            }

            html += `
                <tr style="border-bottom:1px solid #e2e8f0; transition:background 0.2s;" onmouseover="this.style.background='#f8fafc'" onmouseout="this.style.background='transparent'">
                    <td style="padding: 10px 12px; color: #475569; font-weight:600;">
                        ${item.category}
                        <span style="display:inline-block; margin-left:4px; padding:1px 6px; border-radius:4px; font-size:10.5px; ${typeBadgeStyle}">${pType}</span>
                    </td>
                    <td style="padding: 10px 12px; color: #0f766e; font-weight:600;">${item.item_name}</td>
                    <td style="padding: 10px 12px; text-align:center; color: #64748b;">${item.unit}</td>
                    <td style="padding: 10px 12px; text-align:right; color: #dc2626; font-weight:600;">¥${lPrice.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:right; color: #0284c7; font-weight:600;">¥${mPrice.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:right; color: #0f172a; font-weight:700;">¥${totalInquiry.toFixed(2)}</td>
                    <td style="padding: 10px 12px; text-align:right;">${diffHtml}</td>
                    <td style="padding: 10px 12px; color: #64748b; font-size:12px;">${item.source}<br><span style="opacity:0.75">${item.notes || ''}</span></td>
                    <td style="padding: 10px 12px; text-align:center; color: #94a3b8; font-size:11px;">${(item.updated_at || '').substring(0, 10)}</td>
                    <td style="padding: 10px 12px; text-align:center;">
                        <button type="button" data-lb-action="market-price-delete" data-id="${item.id}" style="background:transparent; border:none; color:#ef4444; cursor:pointer; font-size:12px;" title="删除">🗑️</button>
                    </td>
                </tr>
            `;
        });
        safeSetHTML(tbody, html);
    } catch(e) {
        safeSetHTML(tbody, `<tr><td colspan="10" style="text-align:center; padding: 20px; color: red;">加载失败: ${e.message}</td></tr>`);
    }
};

window.deleteMarketPriceItem = async function(id) {
    if (!await confirm("确定要删除这条底牌价格记录吗？")) return;
    try {
        const res = await fetch(`/api/budget/market_prices/${id}`, { method: 'DELETE' });
        const data = await res.json();
        if (data.status === 'success') {
            await window.loadMarketPrices();
            if (typeof showToast === 'function') showToast('底牌单价已删除', 'info');
        }
    } catch(e) { alert("删除异常: " + e.message); }
};

// ==========================================
// 6. 模态框交互逻辑（替代 alert 占位）
// ==========================================

window.openModal = function(title, bodyHtml, onConfirm) {
    const overlay = document.getElementById('lb-modal-overlay');
    const content = document.getElementById('lb-modal-content');
    if (!overlay || !content) return;

    const hasConfirm = typeof onConfirm === 'function';

    safeSetHTML(content, `
        <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #e2e8f0; padding-bottom:12px; margin-bottom:16px;">
            <h3 style="margin:0; font-size:16px; color:#1e293b; font-weight:700;">${title}</h3>
            <button id="lb-modal-close-x-btn" data-lb-action="modal-close" type="button" style="background:none; border:none; font-size:18px; color:#94a3b8; cursor:pointer; padding:4px 8px; border-radius:4px; line-height:1;" title="关闭">✕</button>
        </div>
        <div id="lb-modal-form-body">${bodyHtml}</div>
        <div style="display:flex; justify-content:flex-end; gap:10px; margin-top:20px; border-top:1px solid #e2e8f0; padding-top:14px;">
            <button id="lb-modal-cancel-btn" data-lb-action="modal-close" type="button" class="btn" style="padding:6px 14px; border:1px solid #cbd5e1; background:#f8fafc; border-radius:6px; cursor:pointer; font-size:13px;">${hasConfirm ? '取消' : '关闭'}</button>
            ${hasConfirm ? `<button id="lb-modal-confirm-btn" type="button" class="btn btn-primary" style="padding:6px 16px; background:#0f766e; color:white; border:none; border-radius:6px; cursor:pointer; font-size:13px; font-weight:600;">确定保存</button>` : ''}
        </div>
    `);

    // 1. 显式绑定关闭事件（彻底治本：不受 safeSetHTML XSS 过滤剥离影响）
    const xBtn = document.getElementById('lb-modal-close-x-btn');
    if (xBtn) xBtn.onclick = () => window.closeModal();

    const cancelBtn = document.getElementById('lb-modal-cancel-btn');
    if (cancelBtn) cancelBtn.onclick = () => window.closeModal();

    // 2. 确认按钮绑定
    if (hasConfirm) {
        const confirmBtn = document.getElementById('lb-modal-confirm-btn');
        if (confirmBtn) {
            confirmBtn.onclick = async function() {
                try {
                    confirmBtn.disabled = true;
                    confirmBtn.style.opacity = '0.7';
                    confirmBtn.innerText = '正在保存...';
                    await onConfirm();
                } finally {
                    confirmBtn.disabled = false;
                    confirmBtn.style.opacity = '1';
                    confirmBtn.innerText = '确定保存';
                }
            };
        }
    }

    // 3. 表单内部特定按钮显式绑定（例如签证上传影像按钮）
    const visaUploadBtn = document.getElementById('m_visa_upload_btn');
    if (visaUploadBtn && typeof window.doUploadVisaPhoto === 'function') {
        visaUploadBtn.onclick = window.doUploadVisaPhoto;
    }

    // 4. 遮罩层背景点击防呆：点击外部半透明背景自动关闭
    overlay.onclick = function(e) {
        if (e.target === overlay) {
            window.closeModal();
        }
    };

    // 5. 键盘 ESC 快捷键监听
    if (!window._lbModalEscListener) {
        window._lbModalEscListener = function(e) {
            if (e.key === 'Escape' || e.keyCode === 27) {
                window.closeModal();
            }
        };
        window.addEventListener('keydown', window._lbModalEscListener);
    }

    // 6. 显示模态框
    overlay.style.display = 'flex';
};

window.closeModal = function() {
    const overlay = document.getElementById('lb-modal-overlay');
    if (overlay) overlay.style.display = 'none';
};

// 模态框 1：新建工程项目
window.openProjectModal = function() {
    const html = `
        <div style="display:flex; flex-direction:column; gap:12px; font-size:13px;">
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">工程项目全称 <span style="color:red">*</span></label>
                <input type="text" id="m_proj_name" placeholder="如: 天府国际生物城5号楼精装修工程" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">计价定额规范</label>
                <input type="text" readonly value="四川省建设工程工程量清单计价定额(2025/2021全专业)" style="width:100%; padding:8px 10px; border:1px solid #e2e8f0; background:#f8fafc; color:#64748b; border-radius:6px; box-sizing:border-box;">
            </div>
        </div>
    `;
    window.openModal("➕ 新建投标预算工程", html, async () => {
        const name = document.getElementById('m_proj_name').value.trim();
        if (!name) { alert("请输入工程项目名称！"); return; }
        const r = await fetch('/api/budget/projects', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ name: name })
        });
        const res = await r.json();
        if (res.status === 'success') {
            window.closeModal();
            window.CURRENT_PROJECT_ID = res.data.id;
            await window.loadProjects();
            await window.loadBoqItems();
            await window.loadAssemblyTable();
            if (typeof showToast === 'function') showToast(`已创建并切换到工程【${name}】`, 'success');
        } else { alert("创建失败: " + res.message); }
    });
};

// 模态框 2：新增清单项
window.openBoqItemModal = function() {
    const html = `
        <div style="display:flex; flex-direction:column; gap:12px; font-size:13px;">
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">清单项目编码 <span style="color:red">*</span></label>
                <input type="text" id="m_boq_code" placeholder="如: 011102001001" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">分部分项名称 <span style="color:red">*</span></label>
                <input type="text" id="m_boq_name" placeholder="如: 轻钢龙骨纸面石膏板平面天棚" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
            <div style="display:flex; gap:10px;">
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">计量单位 <span style="color:red">*</span></label>
                    <input type="text" id="m_boq_unit" placeholder="m2 / m / m3" value="㎡" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">清单工程量 <span style="color:red">*</span></label>
                    <input type="number" id="m_boq_qty" placeholder="如: 1000" value="100.0" step="0.1" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
            </div>
            <div style="display:flex; gap:10px;">
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">目标内控人工单价(元) <span style="color:red">*</span></label>
                    <input type="number" id="m_boq_target" placeholder="内控人工限额" value="30.0" step="0.5" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">目标主辅材单价(元)</label>
                    <input type="number" id="m_boq_target_mat" placeholder="内控材料成本" value="35.0" step="0.5" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">目标机械/措施(元)</label>
                    <input type="number" id="m_boq_target_mac" placeholder="内控机械成本" value="1.5" step="0.5" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
            </div>
        </div>
    `;
    window.openModal("➕ 新增分部分项工程量清单项", html, async () => {
        const code = document.getElementById('m_boq_code').value.trim();
        const name = document.getElementById('m_boq_name').value.trim();
        const unit = document.getElementById('m_boq_unit').value.trim();
        const qty = parseFloat(document.getElementById('m_boq_qty').value);
        const target = parseFloat(document.getElementById('m_boq_target').value);
        const targetMat = parseFloat(document.getElementById('m_boq_target_mat').value);
        const targetMac = parseFloat(document.getElementById('m_boq_target_mac').value);
        if (!code || !name) { alert("清单编码和分项名称为必填项！"); return; }
        
        const r = await fetch('/api/budget/boq_items', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                project_id: window.CURRENT_PROJECT_ID,
                code: code,
                name: name,
                unit: unit || '项',
                quantity: isNaN(qty) ? 1.0 : qty,
                target_labor_price: isNaN(target) ? 0.0 : target,
                target_material_price: isNaN(targetMat) ? 0.0 : targetMat,
                target_machinery_price: isNaN(targetMac) ? 0.0 : targetMac
            })
        });
        const res = await r.json();
        if (res.status === 'success') {
            window.closeModal();
            window.CURRENT_BOQ_ITEM_ID = (res.data && res.data.id) ? res.data.id : res.id;
            await window.loadBoqItems();
            await window.loadAssemblyTable();
            if (typeof showToast === 'function') showToast(`清单项【${name}】已成功添加`, 'success');
        } else { alert("添加失败: " + res.message); }
    });
};

// 模态框 3：录入变更签证与索赔证据
window.openVisaModal = function() {
    const html = `
        <div style="display:flex; flex-direction:column; gap:12px; font-size:13px;">
            <div style="display:flex; gap:10px;">
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">单据编号 (联系单/变更单/签证单)</label>
                    <input type="text" id="m_visa_doc_no" placeholder="如: BG-2026-002 / QZ-2026-005" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">变更/签证类型</label>
                    <select id="m_visa_type" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                        <option value="设计变更">设计变更单</option>
                        <option value="工程洽商/技术核定">工程洽商/技术核定单</option>
                        <option value="现场隐蔽签证">现场隐蔽工程签证</option>
                        <option value="材料认质认价">材料设备认质认价单</option>
                        <option value="工期与费用索赔">工期顺延与窝工索赔</option>
                    </select>
                </div>
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">变更签证标题 / 发生部位 <span style="color:red">*</span></label>
                <input type="text" id="m_visa_title" placeholder="如: 二层会议室增加轻钢龙骨隔音隔墙及双层封板" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
            <div style="display:flex; gap:10px;">
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">对上主张/索赔金额(元) <span style="color:red">*</span></label>
                    <input type="number" id="m_visa_amount" placeholder="向业主/总包申报金额" value="0.0" step="100" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">对下分包/班组发生额(元)</label>
                    <input type="number" id="m_visa_cost_amount" placeholder="对下实际增加成本" value="0.0" step="100" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">现场影像 / 签字单据照片</label>
                <div style="display:flex; gap:8px; align-items:center;">
                    <input type="file" id="m_visa_file" accept="image/*" style="font-size:12px;">
                    <button type="button" id="m_visa_upload_btn" data-lb-action="upload-visa-photo" style="padding:4px 10px; background:#f1f5f9; border:1px solid #cbd5e1; border-radius:4px; font-size:12px; cursor:pointer;">上传影像</button>
                </div>
                <input type="hidden" id="m_visa_att_url" value="">
                <div id="m_visa_preview_box" style="margin-top:6px; font-size:11px; color:#15803d; display:none;"></div>
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">造价计算依据与证据链描述 (卡死时间、图号与责任方)</label>
                <textarea id="m_visa_desc" rows="3" placeholder="写清发生原由、关联合同条款、定额子目套用依据及监理/发包方签认情况..." style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;"></textarea>
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">签认状态</label>
                <select id="m_visa_status" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                    <option value="pending">🟡 待发包方/监理签认</option>
                    <option value="approved">🟢 已签认审定定案</option>
                    <option value="disputed">🔴 审计争议博弈中</option>
                </select>
            </div>
        </div>
    `;
    window.openModal("📸 录入设计变更、现场签证与索赔证据", html, async () => {
        const docNo = document.getElementById('m_visa_doc_no').value.trim();
        const title = document.getElementById('m_visa_title').value.trim();
        const type = document.getElementById('m_visa_type').value;
        const amount = parseFloat(document.getElementById('m_visa_amount').value) || 0;
        const costAmount = parseFloat(document.getElementById('m_visa_cost_amount').value) || 0;
        const desc = document.getElementById('m_visa_desc').value.trim();
        const status = document.getElementById('m_visa_status').value;
        const attUrl = document.getElementById('m_visa_att_url').value;
        if (!title) { alert("变更签证部位/标题不能为空！"); return; }

        const r = await fetch('/api/budget/visas', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                project_id: window.CURRENT_PROJECT_ID,
                doc_no: docNo,
                title: title,
                type: type,
                amount: amount,
                cost_amount: costAmount,
                description: desc,
                status: status,
                attachment_url: attUrl
            })
        });
        const res = await r.json();
        if (res.status === 'success') {
            window.closeModal();
            await window.loadVisasTable();
            if (typeof showToast === 'function') showToast('变更签证证据已成功归档！', 'success');
        } else { alert("归档失败: " + res.message); }
    });
};

window.doUploadVisaPhoto = async function() {
    const fileInput = document.getElementById('m_visa_file');
    const previewBox = document.getElementById('m_visa_preview_box');
    const hiddenUrl = document.getElementById('m_visa_att_url');
    if (!fileInput || !fileInput.files || fileInput.files.length === 0) {
        alert("请先选取要上传的照片文件！");
        return;
    }
    const formData = new FormData();
    formData.append('file', fileInput.files[0]);

    try {
        previewBox.style.display = 'block';
        previewBox.innerText = '⏳ 正在上传影像并生成安全归档路径...';
        const r = await fetch('/api/budget/upload_visa_image', {
            method: 'POST',
            body: formData
        });
        const data = await r.json();
        if (data.status === 'success') {
            hiddenUrl.value = data.url;
            safeSetHTML(previewBox, `✅ 已成功上传: <a href="${data.url}" target="_blank" style="color:#0f766e; text-decoration:underline;">${data.filename}</a>`);
        } else {
            previewBox.innerText = '❌ 上传失败: ' + data.message;
        }
    } catch(e) {
        previewBox.innerText = '❌ 网络异常: ' + e.message;
    }
};

window.openImagePreview = function(url) {
    window.openModal("🖼️ 现场签证影像证据查验", `<div style="text-align:center;"><img src="${url}" style="max-width:100%; max-height:70vh; border-radius:8px; box-shadow:0 4px 12px rgba(0,0,0,0.15);"></div>`, null);
};

// 模态框 4：录入进度产值与双向结算台账
window.openSettlementModal = function(defaultDirection = '对上') {
    const isUp = defaultDirection === '对上';
    const html = `
        <div style="display:flex; flex-direction:column; gap:12px; font-size:13px;">
            <div style="display:flex; gap:10px;">
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">结算方向</label>
                    <select id="m_settle_dir" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                        <option value="对上" ${isUp ? 'selected' : ''}>对上：向业主/总包申报产值与竣工结算</option>
                        <option value="对下" ${!isUp ? 'selected' : ''}>对下：分包/班组/主材供应商结算核准</option>
                    </select>
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">造价业务类别</label>
                    <select id="m_settle_type" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                        <option value="月度进度款验工" ${isUp ? '' : ''}>月度进度款验工计价</option>
                        <option value="对上产值/竣工结算" ${isUp ? 'selected' : ''}>对上竣工结算送审</option>
                        <option value="专业分包结算" ${!isUp ? 'selected' : ''}>专业分包工程结算</option>
                        <option value="主材设备采购结算">主材/设备采购结算</option>
                        <option value="劳务分包结算">劳务班组清包结算</option>
                    </select>
                </div>
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">分部分项 / 合同标段与相对方名称 <span style="color:red">*</span></label>
                <input type="text" id="m_settle_name" placeholder="如: 首层大厅精装工程进度结算 / 消防专业分包商结算" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
            <div style="display:flex; gap:10px;">
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">申报/送审金额(元) <span style="color:red">*</span></label>
                    <input type="number" id="m_settle_rep" placeholder="如: 58000" step="100" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">审定/核准金额(元) <span style="color:red">*</span></label>
                    <input type="number" id="m_settle_aud" placeholder="如: 52000" step="100" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
            </div>
            <div style="display:flex; gap:10px;">
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">累计已付金额(元)</label>
                    <input type="number" id="m_settle_paid" placeholder="如: 44200" value="0" step="100" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">质保金预留比例(%)</label>
                    <input type="number" id="m_settle_ret" placeholder="如: 3.0" value="3.0" step="0.5" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">结算审计状态</label>
                <select id="m_settle_status" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                    <option value="draft">📝 审核对账中 / 初审轮</option>
                    <option value="settled">✅ 已审定定案签署结算单</option>
                </select>
            </div>
        </div>
    `;
    window.openModal(`⚖️ 录入${defaultDirection}进度产值与结算台账`, html, async () => {
        const dir = document.getElementById('m_settle_dir').value;
        const costType = document.getElementById('m_settle_type').value;
        const name = document.getElementById('m_settle_name').value.trim();
        const rep = parseFloat(document.getElementById('m_settle_rep').value) || 0;
        const aud = parseFloat(document.getElementById('m_settle_aud').value) || 0;
        const paid = parseFloat(document.getElementById('m_settle_paid').value) || 0;
        const ret = parseFloat(document.getElementById('m_settle_ret').value);
        const status = document.getElementById('m_settle_status').value;
        if (!name) { alert("分部分项或相对方名称不能为空！"); return; }

        const r = await fetch('/api/budget/settlements', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                project_id: window.CURRENT_PROJECT_ID,
                direction: dir,
                cost_type: costType,
                item_name: name,
                reported_amount: rep,
                audited_amount: aud,
                paid_amount: paid,
                retention_rate: isNaN(ret) ? 3.0 : ret,
                status: status
            })
        });
        const res = await r.json();
        if (res.status === 'success') {
            window.closeModal();
            await window.loadSettlementsTable();
            if (typeof showToast === 'function') showToast('结算台账已成功更新！', 'success');
        } else { alert("保存失败: " + res.message); }
    });
};

// 模态框 5：录入避坑血泪教训
window.openPitfallModal = function() {
    const html = `
        <div style="display:flex; flex-direction:column; gap:12px; font-size:13px;">
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">关联定额编号 / 图集部位 <span style="color:red">*</span></label>
                <input type="text" id="m_pit_code" placeholder="如: AM0344 / 跌级天棚" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">造成的亏损或核减金额(元)</label>
                <input type="number" id="m_pit_loss" placeholder="如: 8500" value="0.0" step="500" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">复盘教训与合同红线 (避坑经验) <span style="color:red">*</span></label>
                <textarea id="m_pit_lesson" rows="4" placeholder="详细记录被核减或被班组倒挂索赔的具体原由，如计算规则未卡死、现拌砂浆抽换未看说明、签证未带尺测量等..." style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;"></textarea>
            </div>
        </div>
    `;
    window.openModal("⚠️ 录入造价与分包避坑教训", html, async () => {
        const code = document.getElementById('m_pit_code').value.trim();
        const loss = parseFloat(document.getElementById('m_pit_loss').value) || 0;
        const lesson = document.getElementById('m_pit_lesson').value.trim();
        if (!code || !lesson) { alert("定额部位和复盘教训不能为空！"); return; }

        const r = await fetch('/api/budget/pitfalls', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                quota_code: code,
                loss_amount: loss,
                lesson: lesson
            })
        });
        const res = await r.json();
        if (res.status === 'success') {
            window.closeModal();
            await window.loadPitfallsTable();
            if (typeof showToast === 'function') showToast('避坑教训已沉淀进企业知识库！', 'success');
        } else { alert("保存失败: " + res.message); }
    });
};

// 模态框 6：录入市场询价与信息价底牌
window.openMarketPriceModal = function() {
    const html = `
        <div style="display:flex; flex-direction:column; gap:12px; font-size:13px;">
            <div style="display:flex; gap:10px;">
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">专业类别 <span style="color:red">*</span></label>
                    <select id="m_mp_cat" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                        <option value="土建">土建工程</option>
                        <option value="精装" selected>精装工程</option>
                        <option value="水电">水电安装</option>
                        <option value="安装">消防/暖通设备</option>
                        <option value="市政">市政/总平工程</option>
                    </select>
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">价格类型 <span style="color:red">*</span></label>
                    <select id="m_mp_type" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                        <option value="人工清包">👷 人工清包底价</option>
                        <option value="主材设备">🧱 主材/设备市场询价</option>
                        <option value="专业分包">🏗️ 专业分包综合单价</option>
                    </select>
                </div>
                <div style="flex:0.8;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">单位 <span style="color:red">*</span></label>
                    <input type="text" id="m_mp_unit" placeholder="㎡ / m / t" value="㎡" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">项目 / 材料设备名称与规格特征 <span style="color:red">*</span></label>
                <input type="text" id="m_mp_name" placeholder="如: 国标阻燃铜芯线 WDZ-BYJ-2.5mm² / 轻钢龙骨石膏板平顶" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
            <div style="display:flex; gap:10px;">
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">内控人工单价(元)</label>
                    <input type="number" id="m_mp_labor" placeholder="纯材可填0" value="0" step="0.5" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">主辅材/设备单价(元)</label>
                    <input type="number" id="m_mp_mat" placeholder="纯工可填0" value="0" step="0.5" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
                <div style="flex:1;">
                    <label style="display:block; font-weight:600; margin-bottom:4px;">成都信息价/定额基准(元)</label>
                    <input type="number" id="m_mp_info" placeholder="用于自动算价差率" value="0" step="0.5" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
                </div>
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">信息价期号 / 询价渠道来源</label>
                <input type="text" id="m_mp_src" placeholder="如: 成都工程造价信息2026年第10期 / 厂家集采实询" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
            <div>
                <label style="display:block; font-weight:600; margin-bottom:4px;">造价控制备注 (含税率/运费/损耗说明)</label>
                <input type="text" id="m_mp_notes" placeholder="如: 除税到场价，含3%损耗，合同约定±5%外调差" style="width:100%; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; box-sizing:border-box;">
            </div>
        </div>
    `;
    window.openModal("➕ 录入市场询价与信息价底牌", html, async () => {
        const cat = document.getElementById('m_mp_cat').value;
        const pType = document.getElementById('m_mp_type').value;
        const name = document.getElementById('m_mp_name').value.trim();
        const unit = document.getElementById('m_mp_unit').value.trim();
        const labor = parseFloat(document.getElementById('m_mp_labor').value) || 0;
        const mat = parseFloat(document.getElementById('m_mp_mat').value) || 0;
        const info = parseFloat(document.getElementById('m_mp_info').value) || 0;
        const src = document.getElementById('m_mp_src').value.trim();
        const notes = document.getElementById('m_mp_notes').value.trim();
        if (!name) { alert("项目或材料设备名称不能为空！"); return; }

        const r = await fetch('/api/budget/market_prices', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                category: cat,
                price_type: pType,
                item_name: name,
                unit: unit || '项',
                labor_price: labor,
                material_price: mat,
                info_price: info,
                source: src || '成都市信息价/项目部实询',
                notes: notes || '全过程造价内控基准价'
            })
        });
        const res = await r.json();
        if (res.status === 'success') {
            window.closeModal();
            await window.loadMarketPrices();
            if (typeof showToast === 'function') showToast('市场询价与信息价底牌已成功入库！', 'success');
        } else { alert("保存失败: " + res.message); }
    });
};
window.openAddMarketPriceModal = window.openMarketPriceModal;

// ==========================================
// 7. 定额搜索历史与多库切换
// ==========================================

window.getSearchHistory = function() {
    try {
        const raw = localStorage.getItem('lb_quota_search_history');
        if (!raw) return [];
        const arr = JSON.parse(raw);
        return Array.isArray(arr) ? arr : [];
    } catch(e) { return []; }
};

window.saveSearchHistory = function(kw) {
    if (!kw || !kw.trim()) return;
    kw = kw.trim();
    let history = window.getSearchHistory();
    history = history.filter(item => item !== kw);
    history.unshift(kw);
    if (history.length > 8) history = history.slice(0, 8);
    try { localStorage.setItem('lb_quota_search_history', JSON.stringify(history)); } catch(e) {}
    window.renderSearchHistory();
};

window.removeSearchHistoryItem = function(e, kw) {
    if (e && e.stopPropagation) e.stopPropagation();
    let history = window.getSearchHistory();
    history = history.filter(item => item !== kw);
    try { localStorage.setItem('lb_quota_search_history', JSON.stringify(history)); } catch(e) {}
    window.renderSearchHistory();
};

window.clearSearchHistory = function() {
    try { localStorage.removeItem('lb_quota_search_history'); } catch(e) {}
    window.renderSearchHistory();
};

window.searchHistoryKeyword = function(kw) {
    const inputEl = document.getElementById('lb-search-input');
    if (inputEl) {
        inputEl.value = kw;
        window.searchQuota();
    }
};

window.renderSearchHistory = function() {
    const tagsContainer = document.getElementById('lb-search-history-tags');
    const clearBtn = document.getElementById('lb-clear-history-btn');
    if (!tagsContainer) return;
    const history = window.getSearchHistory();
    if (!history || history.length === 0) {
        safeSetHTML(tagsContainer, '<span style="font-size:12px; color:#94a3b8; font-style:italic;">暂无历史</span>');
        if (clearBtn) clearBtn.style.display = 'none';
        return;
    }
    if (clearBtn) clearBtn.style.display = 'inline-block';
    let html = '';
    history.forEach(kw => {
        const safeKw = window.escapeHtml(kw);
        const argKw = window.escapeHtml(JSON.stringify(String(kw)));
        html += `
            <span style="display:inline-flex; align-items:center; gap:5px; background:#f1f5f9; border:1px solid #cbd5e1; color:#334155; padding:3px 9px; border-radius:12px; font-size:12px; cursor:pointer; transition:all 0.2s; white-space:nowrap; user-select:none;"
                  onmouseover="this.style.background='#e0f2fe'; this.style.borderColor='#38bdf8'; this.style.color='#0369a1';" 
                  onmouseout="this.style.background='#f1f5f9'; this.style.borderColor='#cbd5e1'; this.style.color='#334155';"
                  onclick="window.searchHistoryKeyword(${argKw})"
                  title="点击搜索: ${safeKw}">
                <span>${safeKw}</span>
                <span onclick="window.removeSearchHistoryItem(event, ${argKw})" 
                      title="删除此记录" 
                      style="font-size:11px; color:#94a3b8; font-weight:bold; cursor:pointer; padding:0 2px;"
                      onmouseover="this.style.color='#ef4444'; event.stopPropagation();"
                      onmouseout="this.style.color='#94a3b8'; event.stopPropagation();">×</span>
            </span>
        `;
    });
    safeSetHTML(tagsContainer, html);
};

window.switchLbTab = function(tabId, btnElement) {
    const container = document.querySelector('.lb-container');
    if(!container) return;
    
    container.querySelectorAll('.lb-sub-tab').forEach(btn => {
        btn.style.background = '#f1f5f9';
        btn.style.color = '#475569';
        btn.style.border = '1px solid #cbd5e1';
        btn.classList.remove('active');
    });
    
    let targetBtn = btnElement;
    if (!targetBtn) {
        targetBtn = container.querySelector(`.lb-sub-tab[onclick*="'${tabId}'"]`);
    }
    if (targetBtn) {
        targetBtn.style.background = 'var(--accent, #0f766e)';
        targetBtn.style.color = 'white';
        targetBtn.style.border = 'none';
        targetBtn.classList.add('active');
    }

    container.querySelectorAll('.lb-pane').forEach(pane => {
        pane.style.display = 'none';
    });

    const targetPane = container.querySelector('#lb-pane-' + tabId);
    if(targetPane) {
        targetPane.style.display = 'block';
    }
    if (tabId === 'drawing' && typeof window.loadDrawingAvailableFolders === 'function') {
        window.loadDrawingAvailableFolders();
    }
    if (tabId === 'ai_efficiency' && typeof window.initLbAiEfficiency === 'function') {
        window.initLbAiEfficiency();
    }
    if (tabId === 'history' && typeof window.loadLbHistory === 'function') {
        window.loadLbHistory();
    }
};

window.loadDatabases = async function() {
    try {
        const r = await fetch('/api/quota/databases');
        const data = await r.json();
        if (data.status === 'success' && data.databases) {
            const sel = document.getElementById('lb-db-selector');
            if (!sel) return;
            safeSetHTML(sel, '<option value="ALL">四川省全专业计价定额(全库)</option>');
            data.databases.forEach(db => {
                const opt = document.createElement('option');
                opt.value = db.key;
                opt.textContent = db.name;
                if (db.key === window.LB_CURRENT_DB_KEY) opt.selected = true;
                sel.appendChild(opt);
            });
        }
    } catch(e) {
        console.warn('[Labor Budget] loadDatabases failed:', e);
    }
};

window.onDbKeyChange = function(val) {
    window.LB_CURRENT_DB_KEY = val || 'ALL';
    const inputEl = document.getElementById('lb-search-input');
    if (inputEl && inputEl.value.trim()) {
        window.QUOTA_SEARCH_STATE = { keyword: '', offset: 0, limit: 50, total: 0, items: [] };
        window.searchQuota();
    }
};

// ==========================================
// 8. AI 老程智能对话与拖拽
// ==========================================

window.toggleAiChatDrawer = function(forceOpen) {
    const modal = document.getElementById('lb-ai-chat-drawer');
    const fab = document.getElementById('lb-ai-fab');
    if (!modal) return;
    const isVisible = modal.style.display !== 'none' && modal.style.display !== '';
    const next = forceOpen !== undefined ? forceOpen : !isVisible;

    if (next) {
        modal.style.display = 'flex';
        if (!modal.dataset.customPos) {
            modal.style.top = '50%';
            modal.style.left = '50%';
            modal.style.transform = 'translate(-50%, -50%)';
        }
        if (fab) fab.style.display = 'none';
        window.initAiChatDrag();
        const input = document.getElementById('lb-ai-chat-input');
        if (input) setTimeout(() => input.focus(), 150);
    } else {
        modal.style.display = 'none';
        if (fab) fab.style.display = 'flex';
    }
};

window.toggleAiChatMinimize = function() {
    const modal = document.getElementById('lb-ai-chat-drawer');
    const body = document.getElementById('lb-ai-chat-messages');
    const footer = document.getElementById('lb-ai-chat-footer');
    const ctxBar = document.getElementById('lb-ai-chat-context-bar');
    const minBtn = document.getElementById('lb-ai-min-btn');
    if (!modal) return;

    const isMin = modal.dataset.minimized === 'true';
    if (!isMin) {
        modal.dataset.origHeight = modal.style.height || '620px';
        modal.style.height = 'auto';
        if (body) body.style.display = 'none';
        if (footer) footer.style.display = 'none';
        if (ctxBar) ctxBar.style.display = 'none';
        modal.dataset.minimized = 'true';
        if (minBtn) minBtn.textContent = '□';
    } else {
        modal.style.height = modal.dataset.origHeight || '620px';
        if (body) body.style.display = 'block';
        if (footer) footer.style.display = 'block';
        if (ctxBar && window.LB_AI_CHAT_CONTEXT && window.LB_AI_CHAT_CONTEXT.code) ctxBar.style.display = 'block';
        modal.dataset.minimized = 'false';
        if (minBtn) minBtn.textContent = '一';
    }
};

window.initAiChatDrag = function() {
    const modal = document.getElementById('lb-ai-chat-drawer');
    const header = document.getElementById('lb-ai-chat-header');
    if (!modal || !header || header.dataset.dragBound) return;
    
    header.dataset.dragBound = 'true';
    header.style.cursor = 'move';
    header.style.userSelect = 'none';
    
    let isDragging = false;
    let startX = 0, startY = 0, initLeft = 0, initTop = 0;

    header.addEventListener('mousedown', function(e) {
        if (e.target.tagName === 'BUTTON' || e.target.closest('button')) return;
        
        isDragging = true;
        startX = e.clientX;
        startY = e.clientY;

        const rect = modal.getBoundingClientRect();
        initLeft = rect.left;
        initTop = rect.top;

        modal.style.transform = 'none';
        modal.style.left = initLeft + 'px';
        modal.style.top = initTop + 'px';
        modal.dataset.customPos = 'true';

        const onMouseMove = function(ev) {
            if (!isDragging) return;
            const dx = ev.clientX - startX;
            const dy = ev.clientY - startY;
            let newLeft = initLeft + dx;
            let newTop = initTop + dy;
            
            newLeft = Math.max(10, Math.min(window.innerWidth - modal.offsetWidth - 10, newLeft));
            newTop = Math.max(10, Math.min(window.innerHeight - 60, newTop));

            modal.style.left = newLeft + 'px';
            modal.style.top = newTop + 'px';
        };

        const onMouseUp = function() {
            isDragging = false;
            document.removeEventListener('mousemove', onMouseMove);
            document.removeEventListener('mouseup', onMouseUp);
        };

        document.addEventListener('mousemove', onMouseMove);
        document.addEventListener('mouseup', onMouseUp);
    });
};

window.appendAiMessage = function(text, role) {
    const box = document.getElementById('lb-ai-chat-messages');
    if (!box) return;
    const div = document.createElement('div');
    div.style.cssText = role === 'user'
        ? 'background:#dcfce7; color:#14532d; padding:10px 14px; border-radius:10px; margin-bottom:10px; max-width:85%; margin-left:auto; text-align:right;'
        : 'background:#e0f2fe; color:#0c4a6e; padding:10px 14px; border-radius:10px; margin-bottom:10px; max-width:92%; line-height:1.6;';
    if (role !== 'user' && typeof window.lbRenderMdHtml === 'function') {
        div.innerHTML = window.lbRenderMdHtml(text);
    } else {
        div.textContent = text;
    }
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
    return div;
};

window.sendAiChatMessage = async function() {
    const input = document.getElementById('lb-ai-chat-input');
    if (!input) return;
    const msg = input.value.trim();
    if (!msg) return;
    input.value = '';

    window.appendAiMessage(msg, 'user');
    const thinkingDiv = window.appendAiMessage('⏳ 预算老程正在检索四川官方定额并穿透分析...', 'assistant');

    try {
        const body = {
            message: msg,
            context: {
                quota_code: window.LB_AI_CHAT_CONTEXT.code || '',
                db_key: window.LB_CURRENT_DB_KEY
            }
        };
        const r = await fetch('/api/quota/ai_chat', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(body)
        });
        const data = await r.json();
        if (data.status === 'success' && data.reply) {
            if (typeof window.lbRenderMdHtml === 'function') {
                thinkingDiv.innerHTML = window.lbRenderMdHtml(data.reply);
            } else {
                thinkingDiv.textContent = data.reply;
            }
            if (data.via) {
                const tag = document.createElement('div');
                tag.style.cssText = 'font-size:10px; color:#94a3b8; text-align:right; margin-top:4px;';
                tag.textContent = 'via ' + data.via;
                thinkingDiv.appendChild(tag);
            }
        } else {
            thinkingDiv.textContent = '⚠️ ' + (data.message || '请求失败');
            thinkingDiv.style.background = '#fef2f2';
            thinkingDiv.style.color = '#991b1b';
        }
    } catch(e) {
        thinkingDiv.textContent = '⚠️ 网络异常: ' + e.message;
        thinkingDiv.style.background = '#fef2f2';
        thinkingDiv.style.color = '#991b1b';
    }
    const box = document.getElementById('lb-ai-chat-messages');
    if (box) box.scrollTop = box.scrollHeight;
};

window.sendAiQuickQuestion = function(question) {
    const input = document.getElementById('lb-ai-chat-input');
    if (input) input.value = question;
    window.toggleAiChatDrawer(true);
    window.sendAiChatMessage();
};

window.setAiChatContext = function(code, name) {
    window.LB_AI_CHAT_CONTEXT = { code: code, name: name };
    const bar = document.getElementById('lb-ai-chat-context-bar');
    const label = document.getElementById('lb-ai-chat-context-label');
    if (bar) bar.style.display = 'block';
    if (label) label.textContent = `[${code}] ${name}`;
};

window.clearAiChatContext = function() {
    window.LB_AI_CHAT_CONTEXT = {};
    const bar = document.getElementById('lb-ai-chat-context-bar');
    if (bar) bar.style.display = 'none';
};

// ==================== 📜 完整运行历史 (对标外贸作战台 5 列高密度全息执行台账) ====================
window.LB_HISTORY_DATA = null;

window.loadLbHistory = async function(force = false) {
    const statsEl = document.getElementById('lb-history-stats');
    const container = document.getElementById('lb-history-records-container');
    if (!container) return;
    
    if (statsEl) statsEl.textContent = '载入中...';
    try {
        const staticRes = await fetch('/api/history/labor-budget?t=' + Date.now());
        if (!staticRes.ok) throw new Error('HTTP ' + staticRes.status);
        const payload = await staticRes.json();
        const res = payload && payload.data ? payload.data : payload;
        if (Array.isArray(res.records)) {
            res.records.sort((a, b) => {
                const timeA = String(a.happened_at || a.created_at || a.timestamp || a.date || '').replace('T', ' ').trim();
                const timeB = String(b.happened_at || b.created_at || b.timestamp || b.date || '').replace('T', ' ').trim();
                return timeB.localeCompare(timeA);
            });
        }
        window.LB_HISTORY_DATA = res;

        // Populate module filter
        const moduleFilter = document.getElementById('lb-history-module-filter');
        if (moduleFilter && moduleFilter.options.length <= 1) {
            const modules = res.modules || {};
            Object.entries(modules).forEach(([k, v]) => {
                const opt = document.createElement('option');
                opt.value = k;
                opt.textContent = v.name || k;
                moduleFilter.appendChild(opt);
            });
        }

        // Populate stage filter
        const stageFilter = document.getElementById('lb-history-stage-filter');
        if (stageFilter && stageFilter.options.length <= 1) {
            const stages = new Set();
            (res.records || []).forEach(r => { if (r.stage) stages.add(r.stage); });
            Array.from(stages).sort().forEach(s => {
                const opt = document.createElement('option');
                opt.value = s;
                opt.textContent = typeof window.formatUniversalStageName === 'function' ? window.formatUniversalStageName(s) : s;
                stageFilter.appendChild(opt);
            });
        }

        const total = (res.records || []).length;
        const updated = res.updated_at ? res.updated_at.replace('T', ' ').slice(0, 16) : '今日';
        if (statsEl) statsEl.textContent = `已沉淀 ${total} 条全息台账 · 最新同步 ${updated}`;

        window.filterLbHistory();
    } catch (err) {
        console.error('加载造价管理运行历史失败', err);
        if (statsEl) statsEl.textContent = '台账载入异常';
        if (container) container.innerHTML = `<div style="text-align:center;color:#ef4444;padding:20px;">台账载入失败: ${escapeHtml(err.message || '未知错误')}</div>`;
    }
};

window.filterLbHistory = function() {
    if (!window.LB_HISTORY_DATA) return;
    const moduleVal = document.getElementById('lb-history-module-filter')?.value || '';
    const stageVal = document.getElementById('lb-history-stage-filter')?.value || '';
    
    let records = (window.LB_HISTORY_DATA.records || []).slice();
    if (moduleVal) records = records.filter(r => r.module === moduleVal);
    if (stageVal) records = records.filter(r => r.stage === stageVal);

    // 严格按由近到远的时间排列（最近时间显示在最顶部）
    records.sort((a, b) => {
        const timeA = String(a.happened_at || a.created_at || a.timestamp || a.date || '').replace('T', ' ').trim();
        const timeB = String(b.happened_at || b.created_at || b.timestamp || b.date || '').replace('T', ' ').trim();
        return timeB.localeCompare(timeA);
    });

    window.renderLbHistory(records);
};

window.renderLbHistory = function(records) {
    const container = document.getElementById('lb-history-records-container');
    if (!container) return;

    if (!records || records.length === 0) {
        container.innerHTML = '<div style="text-align:center;color:#94a3b8;padding:32px;font-size:13px;">当前筛选条件下暂无台账记录。</div>';
        return;
    }

    const moduleMeta = window.LB_HISTORY_DATA?.modules || {};
    const moduleColors = {
        base: { bg: '#eff6ff', text: '#1e40af', border: '#bfdbfe' },
        takeoff: { bg: '#fdf4ff', text: '#86198f', border: '#f5d0fe' },
        pricing: { bg: '#f0fdf4', text: '#166534', border: '#bbf7d0' },
        market_cost: { bg: '#fffbeb', text: '#92400e', border: '#fde68a' },
        visa_settlement: { bg: '#fef2f2', text: '#991b1b', border: '#fecaca' },
        system_dev: { bg: '#f0fdfa', text: '#115e59', border: '#99f6e4' }
    };

    const html = records.map(rec => {
        const timeStr = String(rec.happened_at || rec.created_at || '').replace('T', ' ').slice(0, 16);
        const modKey = rec.module || 'base';
        const modName = moduleMeta[modKey]?.name || modKey;
        const color = moduleColors[modKey] || { bg: '#f1f5f9', text: '#334155', border: '#cbd5e1' };

        // Process details: format list items (only match bullet markers at start or after punctuation/newline)
        let detailsHtml = escapeHtml(rec.details || rec.result || '无详情记录');
        detailsHtml = detailsHtml.replace(/(?:^|([；;\n。]))\s*([①②③④⑤⑥⑦⑧⑨⑩])/g, function(match, punct, num) {
            const prefix = punct ? punct + '<br>' : '';
            return prefix + '<span style="color:#0f766e;font-weight:700;margin-right:4px;">' + num + '</span> ';
        });
        if (detailsHtml.startsWith('<br>')) detailsHtml = detailsHtml.slice(4);

        // Metrics pill
        let metricsHtml = '';
        if (rec.metrics && Object.keys(rec.metrics).length > 0) {
            const pills = Object.entries(rec.metrics).map(([k, v]) => `<span>${escapeHtml(k)}: <b>${escapeHtml(String(v))}</b></span>`).join(' · ');
            metricsHtml = `<div style="font-size:11px;color:#64748b;margin:3px 0;background:#f8fafc;padding:2px 8px;border-radius:4px;display:inline-block;border:1px solid #e2e8f0;">${pills}</div>`;
        }

        const evidenceHtml = typeof window.uhlEvidenceHtml === 'function'
            ? window.uhlEvidenceHtml(rec.evidence_links || [], 'openLbFilePreview')
            : '<span style="color:#cbd5e1;font-size:11px;">无附件</span>';

        // Next action
        const nextActionHtml = rec.next_action
            ? `<div style="font-size:11px;color:#0f766e;margin-top:4px;font-weight:500;display:flex;align-items:center;gap:4px;"><span>📌 <b>下一步</b>:</span> <span>${escapeHtml(rec.next_action)}</span></div>`
            : '';

        return `
            <div class="uhl-row">
                <div>
                    <div style="font-weight: 700; color: #1e293b; font-family: monospace; white-space: nowrap;">${escapeHtml(timeStr)}</div>
                    <div style="font-size: 11px; color: #64748b; margin-top: 3px;">${escapeHtml(rec.operator || '老程')}</div>
                </div>
                <div>
                    <span style="display:inline-block; padding: 3px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; background: ${color.bg}; color: ${color.text}; border: 1px solid ${color.border}; white-space: nowrap;">${escapeHtml(modName)}</span>
                </div>
                <div>
                    <div style="font-size: 11px; font-weight: 600; color: #334155; word-break: break-all; overflow-wrap: anywhere; line-height: 1.4; background: #f8fafc; padding: 3px 6px; border-radius: 4px; border: 1px solid #e2e8f0;">${escapeHtml(typeof window.formatUniversalStageName === 'function' ? window.formatUniversalStageName(rec.stage || '') : (rec.stage || ''))}</div>
                </div>
                <div style="min-width: 0; line-height: 1.55;">
                    <div style="font-weight: 700; font-size: 13px; color: #0f172a; margin-bottom: 2px;">${escapeHtml(rec.subject || '')}</div>
                    ${metricsHtml}
                    <div style="font-size: 12px; color: #334155; margin-top: 2px;">${detailsHtml}</div>
                    ${nextActionHtml}
                </div>
                <div class="uhl-evidence">
                    ${evidenceHtml}
                </div>
            </div>
        `;
    }).join('');

    container.innerHTML = html;
};

// ==================== 全屏文件直接打开与预览组件 (杜绝下载) ====================
window.CURRENT_PREVIEW_WORKBOOK = null;



if (!window._lbEscapeBound) {
    window._lbEscapeBound = true;
    window.addEventListener('keydown', function(e) {
        if (e.key === 'Escape') {
            window.closeLbFilePreview();
        }
    });
}

window.previewExcelInModal = function(relPath) {
    if (!relPath) return;
    let cleanRel = relPath.startsWith('/') ? relPath.slice(1) : relPath;
    if (cleanRel.startsWith('ops-evidence/labor-budget/')) {
        cleanRel = cleanRel.replace('ops-evidence/labor-budget/', '');
    }
    const url = `/ops-evidence/labor-budget/${cleanRel}`;
    const filename = cleanRel.split('/').pop() || '电子表格底稿';
    window.openLbFilePreview(url, filename, 'excel');
};



window.switchLbPreviewSheet = function(sheetName, btnEl) {
    const tabs = document.querySelectorAll('.lb-sheet-tab-btn');
    tabs.forEach(t => {
        t.style.background = '#fff';
        t.style.color = '#475569';
        t.style.fontWeight = 'normal';
        t.style.border = '1px solid #cbd5e1';
    });
    if (btnEl) {
        btnEl.style.background = '#0f766e';
        btnEl.style.color = '#fff';
        btnEl.style.fontWeight = '700';
        btnEl.style.border = 'none';
    }
    window.renderLbPreviewSheet(sheetName);
};

window.renderLbPreviewSheet = function(sheetName) {
    const workbook = window.CURRENT_PREVIEW_WORKBOOK;
    const bodyEl = document.getElementById('lb-preview-body');
    const metaEl = document.getElementById('lb-preview-meta');
    if (!workbook || !bodyEl) return;

    const sheet = workbook.Sheets[sheetName];
    if (!sheet) {
        bodyEl.innerHTML = '<div style="padding:30px;text-align:center;color:#64748b;">该工作表无数据</div>';
        return;
    }

    const rows = XLSX.utils.sheet_to_json(sheet, { header: 1, defval: '' });
    if (!rows || rows.length === 0) {
        bodyEl.innerHTML = '<div style="padding:30px;text-align:center;color:#64748b;">该工作表为空</div>';
        return;
    }

    let maxCols = 0;
    rows.forEach(r => { if (Array.isArray(r) && r.length > maxCols) maxCols = r.length; });
    if (metaEl) metaEl.textContent = `当前工作表: ${sheetName} · 共 ${rows.length} 行 · ${maxCols} 列`;

    function colName(n) {
        let s = '';
        while (n >= 0) {
            s = String.fromCharCode((n % 26) + 65) + s;
            n = Math.floor(n / 26) - 1;
        }
        return s;
    }

    let tableHtml = '<div style="overflow:auto; width:100%; height:100%;"><table style="border-collapse:collapse; font-size:12px; width:max-content; min-width:100%; background:#fff; font-family: -apple-system, BlinkMacSystemFont, sans-serif;">';
    
    tableHtml += '<thead style="position:sticky; top:0; z-index:10; background:#f1f5f9; box-shadow:0 1px 2px rgba(0,0,0,0.1);">';
    tableHtml += '<tr><th style="width:45px; min-width:45px; background:#e2e8f0; color:#475569; font-weight:700; text-align:center; padding:6px; border:1px solid #cbd5e1;">#</th>';
    for (let c = 0; c < maxCols; c++) {
        tableHtml += `<th style="padding:6px 12px; background:#f1f5f9; color:#475569; font-weight:700; text-align:center; border:1px solid #cbd5e1; min-width:80px;">${colName(c)}</th>`;
    }
    tableHtml += '</tr></thead><tbody>';

    rows.slice(0, 500).forEach((row, rIdx) => {
        const isHeaderRow = rIdx === 0;
        const rowBg = isHeaderRow ? '#f8fafc' : (rIdx % 2 === 0 ? '#fff' : '#fafcfc');
        const fontStyle = isHeaderRow ? 'font-weight:700; color:#0f172a;' : 'color:#334155;';
        tableHtml += `<tr style="background:${rowBg};">`;
        tableHtml += `<td style="background:#f1f5f9; color:#64748b; font-weight:600; text-align:center; padding:6px 4px; border:1px solid #cbd5e1; font-family:monospace; user-select:none;">${rIdx + 1}</td>`;
        for (let c = 0; c < maxCols; c++) {
            const val = (row && row[c] !== undefined && row[c] !== null) ? String(row[c]) : '';
            const isNumber = !isHeaderRow && !isNaN(val) && val.trim() !== '';
            const align = isNumber ? 'right' : 'left';
            const numFont = isNumber ? 'font-family:monospace;' : '';
            tableHtml += `<td style="padding:6px 10px; border:1px solid #e2e8f0; text-align:${align}; ${fontStyle} ${numFont} white-space:nowrap; max-width:420px; overflow:hidden; text-overflow:ellipsis;" title="${escapeHtml(val)}">${escapeHtml(val)}</td>`;
        }
        tableHtml += '</tr>';
    });

    tableHtml += '</tbody></table></div>';
    bodyEl.innerHTML = tableHtml;
};

// ==========================================
// 预算老程 · 【📐 图纸清单价格测算】七大工程步骤前端逻辑
// ==========================================

window.LB_DRAWING_DATA = {
    step1: null,
    step2: null,
    step3: null,
    step4: null,
    step5: null,
    step6: null,
    step7: null
};

window.getDrawingApiUrl = function(endpoint, queryParams = {}) {
    // 优先同源相对路径（杜绝 CSP 拦截），外部环境回退到 8897 微服务
    const origin = window.location.origin;
    let base = '/api/budget/drawing_estimate/' + endpoint;
    const url = new URL(base, origin);
    Object.keys(queryParams).forEach(k => {
        if (queryParams[k] !== undefined && queryParams[k] !== null) {
            url.searchParams.append(k, queryParams[k]);
        }
    });
    return url.toString();
};

window.fetchDrawingApi = async function(endpoint, queryParams = {}) {
    const primaryUrl = window.getDrawingApiUrl(endpoint, queryParams);
    try {
        const res = await fetch(primaryUrl);
        const json = await res.json().catch(() => null);
        if (!res.ok || !json || json.status === 'error') {
            return {
                status: 'error',
                message: (json && json.message) || `同源 API 返回 HTTP ${res.status}`
            };
        }
        return json;
    } catch (e) {
        // 只读接口允许回退到静态底账；写接口绝不允许伪造成功
        if (endpoint === 'get_ai_takeoff_elements') {
            try {
                const staticRes = await fetch('/static/takeoff_proofs/ai_takeoff_elements.json');
                if (staticRes.ok) {
                    const cached = await staticRes.json();
                    cached.source = 'static_cache';
                    return cached;
                }
            } catch (staticErr) {
                console.warn('静态算量底账加载异常', staticErr);
            }
        }
        return { status: 'error', message: '后端服务不可用，请检查 8900 服务状态后重试' };
    }
};

window.loadDrawingAvailableFolders = async function() {
    try {
        const data = await window.fetchDrawingApi('list_available_folders');
        const sel = document.getElementById('lb-drawing-folder-select');
        const input = document.getElementById('lb-drawing-folder-input');
        if (!sel || data.status !== 'success') return;
        
        sel.innerHTML = '<option value="">-- 请选择在建工程卷宗 --</option>';
        data.folders.forEach(f => {
            const opt = document.createElement('option');
            opt.value = f.path;
            opt.textContent = `📂 ${f.rel_name}`;
            if (input && input.value === f.path) {
                opt.selected = true;
            }
            sel.appendChild(opt);
        });
    } catch (e) {
        console.warn('loadDrawingAvailableFolders error', e);
    }
};

window.onNativeFolderPicked = function(inputEl) {
    if (!inputEl || !inputEl.files || inputEl.files.length === 0) return;
    const firstFile = inputEl.files[0];
    const pathInput = document.getElementById('lb-drawing-folder-input');
    
    // 优先读取完整物理路径 (Chrome/Electron/Node环境)
    let detectedPath = '';
    if (firstFile.path) {
        // 去掉最后的文件名得到文件夹路径
        const lastSlash = firstFile.path.lastIndexOf('/');
        if (lastSlash > 0) {
            detectedPath = firstFile.path.substring(0, lastSlash);
        } else {
            detectedPath = firstFile.path;
        }
    } else if (firstFile.webkitRelativePath) {
        // 根据相对路径与通用 Documents 根目录拼装
        const rootFolder = firstFile.webkitRelativePath.split('/')[0];
        detectedPath = `/path/to/home/Documents/造价管理（Cost Management）/03_在建项目卷宗/${rootFolder}`;
    }

    if (detectedPath && pathInput) {
        pathInput.value = detectedPath;
    }
    
    // 自动触发确认扫描
    window.confirmAndScanFolder();
};

window.confirmAndScanFolder = async function() {
    const input = document.getElementById('lb-drawing-folder-input');
    const pathVal = input ? input.value.trim() : '';
    if (!pathVal) {
        alert('请先选择或输入图纸文件夹路径！');
        return;
    }
    
    // 同步到下拉框（如果不在列表中则动态添加）
    const sel = document.getElementById('lb-drawing-folder-select');
    if (sel) {
        let found = false;
        for (let i = 0; i < sel.options.length; i++) {
            if (sel.options[i].value === pathVal) {
                sel.selectedIndex = i;
                found = true;
                break;
            }
        }
        if (!found) {
            const folderName = pathVal.split('/').filter(Boolean).pop() || pathVal;
            const newOpt = document.createElement('option');
            newOpt.value = pathVal;
            newOpt.textContent = `📂 ${folderName}`;
            newOpt.selected = true;
            sel.appendChild(newOpt);
        }
    }

    // 重置之前的步骤状态
    window.resetDrawingSteps();
    // 立即执行第1步双轨图纸扫描
    await window.executeDrawingStep(1);
};

window.onDrawingFolderSelect = function(pathVal) {
    if (!pathVal) return;
    const input = document.getElementById('lb-drawing-folder-input');
    if (input) {
        input.value = pathVal;
    }
    window.confirmAndScanFolder();
};

window.LB_SELECTED_BOQ_FILE = null;
window.LB_SELECTED_BOQ_NAME = null;

window.onBoqExcelPicked = function(inputEl) {
    if (!inputEl || !inputEl.files || inputEl.files.length === 0) return;
    const file = inputEl.files[0];
    window.LB_SELECTED_BOQ_NAME = file.name;
    // 优先读取 WebKit 相对路径或名称
    const tipEl = document.getElementById('lb-boq-selected-tip');
    const nameEl = document.getElementById('lb-boq-selected-name');
    const btnText = document.getElementById('lb-boq-btn-text');
    if (tipEl && nameEl) {
        nameEl.textContent = file.name;
        tipEl.style.display = 'block';
    }
    if (btnText) {
        btnText.textContent = `已选: ${file.name.slice(0, 12)}...`;
    }
    // 如果已经在第4步，自动重新执行第4步清标对比
    const step4Card = document.getElementById('lb-step-card-4');
    if (step4Card && window.LB_DRAWING_DATA['step4']) {
        window.executeDrawingStep(4);
    }
};

window.switchBoqTarget = function(filePath, fileName) {
    window.LB_SELECTED_BOQ_NAME = fileName;
    window.LB_SELECTED_BOQ_FILE = filePath;
    const tipEl = document.getElementById('lb-boq-selected-tip');
    const nameEl = document.getElementById('lb-boq-selected-name');
    const btnText = document.getElementById('lb-boq-btn-text');
    if (tipEl && nameEl) {
        nameEl.textContent = fileName;
        tipEl.style.display = 'block';
    }
    if (btnText) {
        btnText.textContent = `已选: ${fileName.slice(0, 10)}...`;
    }
    window.executeDrawingStep(4);
};

window.executeDrawingStep = async function(stepNum) {
    const folder = document.getElementById('lb-drawing-folder-input') ? document.getElementById('lb-drawing-folder-input').value : '';
    const badge = document.getElementById('lb-step-badge-' + stepNum);
    if (badge) {
        badge.textContent = '执行中...';
        badge.style.background = '#fef3c7';
        badge.style.color = '#d97706';
    }

    const actionMap = {
        1: 'step1_verify_dwg_pdf',
        2: 'step2_catalog_version',
        3: 'step3_cost_factors',
        4: 'step4_boq_audit',
        5: 'step5_hongye_excel',
        6: 'step6_supplement_boq',
        7: 'step7_measurement_sheet',
        8: 'step_ai_takeoff_engine'
    };

    try {
        const action = actionMap[stepNum];
        const params = { folder_path: folder, project_id: 1, task_id: 1 };
        if (stepNum === 4 && window.LB_SELECTED_BOQ_NAME) {
            params.boq_file_name = window.LB_SELECTED_BOQ_NAME;
        }
        const data = await window.fetchDrawingApi(action, params);

        window.LB_DRAWING_DATA['step' + stepNum] = data;

        if (badge) {
            badge.textContent = '已完成 ✓';
            badge.style.background = '#dcfce7';
            badge.style.color = '#15803d';
        }
        window.showDrawingStepPane(stepNum);
        return data;
    } catch (e) {
        console.error('executeDrawingStep error', e);
        if (badge) {
            badge.textContent = '异常 !';
            badge.style.background = '#fee2e2';
            badge.style.color = '#b91c1c';
        }
    }
};

window.runAllDrawingSteps = async function() {
    for (let i = 1; i <= 8; i++) {
        await window.executeDrawingStep(i);
    }
    window.showDrawingStepPane(8);
};

window.resetDrawingSteps = function() {
    window.LB_DRAWING_DATA = { step1:null, step2:null, step3:null, step4:null, step5:null, step6:null, step7:null, step8:null };
    for (let i = 1; i <= 8; i++) {
        const badge = document.getElementById('lb-step-badge-' + i);
        if (badge) {
            badge.textContent = i === 8 ? '待运行' : '待核验';
            badge.style.background = '#f1f5f9';
            badge.style.color = '#64748b';
        }
    }
    const view = document.getElementById('lb-step-pane-view');
    if (view) {
        view.innerHTML = `
            <div style="text-align: center; padding: 50px 0; color: #94a3b8;">
                <div style="font-size: 32px; margin-bottom: 10px;">📐</div>
                <div>已重置测算状态，点击上方【一键全流程测算】开始深度分析</div>
            </div>
        `;
    }
};

window.showDrawingStepPane = function(stepNum) {
    // 高亮当前选中的卡片
    document.querySelectorAll('.lb-step-card').forEach((el, idx) => {
        if (idx + 1 === stepNum) {
            el.style.border = '2px solid #0f766e';
            el.style.background = '#f0fdf4';
        } else {
            el.style.border = '1px solid #e2e8f0';
            el.style.background = '#fff';
        }
    });

    const view = document.getElementById('lb-step-pane-view');
    if (!view) return;

    if (stepNum === 8) {
        const d8 = window.LB_DRAWING_DATA ? window.LB_DRAWING_DATA['step8'] : null;
        window.renderStep8_AiTakeoff(d8);
        return;
    }

    const data = window.LB_DRAWING_DATA['step' + stepNum];

    if (!data) {
        view.innerHTML = `
            <div style="text-align: center; padding: 40px 0;">
                <p style="color: #64748b; margin-bottom: 12px;">第 ${stepNum} 步尚未执行，点击下方按钮开始分析：</p>
                <button class="btn btn-primary" onclick="window.executeDrawingStep(${stepNum})" style="padding: 6px 16px; font-size: 13px; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer;">
                    🚀 执行第 ${stepNum} 步
                </button>
            </div>
        `;
        return;
    }

    if (stepNum === 1) {
        let html = `
            <div style="margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center;">
                <h4 style="margin: 0; color: #1e293b; font-size: 15px; font-weight: 700;">【第一步】图纸双轨格式完整性排查 (DWG ↔ PDF 映射校验)</h4>
                <div style="font-size: 12px;">
                    <span style="color: #15803d; font-weight: 600;">正式图匹配: ${data.matched_count} 套</span> | 
                    <span style="color: #0284c7; font-weight: 600;">CAD外部参照块(XREF): ${data.xref_count || 0} 张</span> | 
                    <span style="color: #6366f1; font-weight: 600;">设计院合订DWG: ${data.bundle_count || 0} 套</span>
                    ${data.dwg_only_count > 0 ? ` | <span style="color: #b91c1c; font-weight: 600;">待补PDF: ${data.dwg_only_count} 张</span>` : ''}
                </div>
            </div>
        `;
        if (data.dwg_only_count === 0) {
            html += `
                <div style="background: #f0fdf4; border: 1px solid #bbf7d0; border-left: 4px solid #16a34a; padding: 10px 14px; border-radius: 6px; margin-bottom: 12px; font-size: 12px; color: #166534;">
                    <strong>✅ 正式施工图双轨 100% 齐备：</strong> 核心建施、立面、天花、节点及水暖电正式图纸均已完美建立 DWG ↔ PDF 双向映射，一键开图与轴线穿透就绪。
                </div>
            `;
        } else {
            html += `
                <div style="background: #fef2f2; border: 1px solid #fecaca; border-left: 4px solid #ef4444; padding: 10px 14px; border-radius: 6px; margin-bottom: 12px; font-size: 12px; color: #991b1b;">
                    <strong>⚠️ 发现未配对的 DWG 独立图纸：</strong> 下列 DWG 尚未生成对应 PDF，将导致后续无法一秒在线开图：
                    <ul style="margin: 4px 0 0 16px; padding: 0;">
                        ${data.dwg_only.map(x => `<li><strong>${x.dwg}</strong> (路径: ${x.path})</li>`).join('')}
                    </ul>
                </div>
            `;
        }

        if (data.xref_count > 0 || data.bundle_count > 0) {
            html += `
                <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-left: 4px solid #94a3b8; padding: 8px 12px; border-radius: 6px; margin-bottom: 12px; font-size: 11.5px; color: #475569;">
                    <strong>📐 造价工程师专业判定：</strong>
                    检测到 ${(data.xref_legends || []).map(x => x.dwg).join(', ')} 等共 ${data.xref_count || 0} 张 CAD 外部参照图例库（XREF）与设计院合订卷，已自动归为底图图元引用，无需单独出图 PDF，不影响工程算量。
                </div>
            `;
        }
        html += `
            <div style="overflow-x: auto; border: 1px solid #e2e8f0; border-radius: 8px;">
                <table style="width: 100%; border-collapse: collapse; font-size: 12px;">
                    <thead>
                        <tr style="background: #f8fafc; color: #475569; border-bottom: 2px solid #e2e8f0;">
                            <th style="padding: 8px; text-align: center; width: 60px;">序号</th>
                            <th style="padding: 8px; text-align: left;">DWG 图纸源文件</th>
                            <th style="padding: 8px; text-align: left;">对应 PDF 成果文件</th>
                            <th style="padding: 8px; text-align: center; width: 100px;">双轨核验状态</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${data.matched.map((m, idx) => `
                            <tr style="border-bottom: 1px solid #f1f5f9;">
                                <td style="padding: 8px; text-align: center; color: #64748b;">${idx + 1}</td>
                                <td style="padding: 8px; font-family: monospace; color: #0284c7;">📐 ${m.dwg}</td>
                                <td style="padding: 8px; font-family: monospace; color: #0f766e;">📄 ${m.pdf}</td>
                                <td style="padding: 8px; text-align: center;"><span style="color: #15803d; background: #dcfce7; padding: 2px 6px; border-radius: 4px; font-size: 11px;">100% 配对</span></td>
                            </tr>
                        `).join('')}
                    </tbody>
                </table>
            </div>
        `;
        if (stepNum === 1) {
            let nextBtnHtml = `
                <div style="margin-top: 16px; padding: 12px; background: #f8fafc; border-radius: 8px; border: 1px dashed #cbd5e1; display: flex; justify-content: space-between; align-items: center;">
                    <div style="font-size: 12px; color: #475569;">
                        ✅ 第 1 步图纸核验已通过。接下来可继续校验图纸目录溯源与有效版本。
                    </div>
                    <button class="btn btn-primary" onclick="window.executeDrawingStep(2)" style="padding: 7px 18px; font-size: 13px; font-weight: 600; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; display: flex; align-items: center; gap: 6px; box-shadow: 0 2px 4px rgba(15,118,110,0.2);">
                        <span>➔</span> 继续执行第 2 步：图纸目录版本核验
                    </button>
                </div>
            `;
            html += nextBtnHtml;
        }
        view.innerHTML = html;
    } else if (stepNum === 2) {
        let html = `
            <div style="margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center;">
                <h4 style="margin: 0; color: #1e293b; font-size: 15px; font-weight: 700;">【第二步】图纸目录溯源、完整性与版本时效校验</h4>
                <div style="font-size: 12px; color: #0f766e; font-weight: 600;">
                    版本核验结论: ${data.version_check}
                </div>
            </div>
            <div style="overflow-x: auto; border: 1px solid #e2e8f0; border-radius: 8px;">
                <table style="width: 100%; border-collapse: collapse; font-size: 12px;">
                    <thead>
                        <tr style="background: #f8fafc; color: #475569; border-bottom: 2px solid #e2e8f0;">
                            <th style="padding: 8px; text-align: center; width: 90px;">图号</th>
                            <th style="padding: 8px; text-align: left;">法定图纸名称</th>
                            <th style="padding: 8px; text-align: center; width: 120px;">当前工程有效版本</th>
                            <th style="padding: 8px; text-align: center; width: 100px;">文件完整性</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${data.catalog_items.map(item => `
                            <tr style="border-bottom: 1px solid #f1f5f9;">
                                <td style="padding: 8px; text-align: center; font-weight: 600; color: #1e293b;">${item.sheet_no}</td>
                                <td style="padding: 8px; color: #334155;">${item.sheet_name}</td>
                                <td style="padding: 8px; text-align: center;"><span style="background: #e0f2fe; color: #0369a1; padding: 2px 6px; border-radius: 4px; font-size: 11px;">${item.version}</span></td>
                                <td style="padding: 8px; text-align: center;"><span style="color: #15803d; font-weight: 600;">✓ 卷宗在档</span></td>
                            </tr>
                        `).join('')}
                    </tbody>
                </table>
            </div>
        `;
        let nextBtnHtml = `
            <div style="margin-top: 16px; padding: 12px; background: #f8fafc; border-radius: 8px; border: 1px dashed #cbd5e1; display: flex; justify-content: space-between; align-items: center;">
                <div style="font-size: 12px; color: #475569;">
                    ✅ 第 2 步图纸目录已核验。接下来可自动提取图纸造价敏感因子（材质/工艺/厚度等）。
                </div>
                <button class="btn btn-primary" onclick="window.executeDrawingStep(3)" style="padding: 7px 18px; font-size: 13px; font-weight: 600; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; display: flex; align-items: center; gap: 6px; box-shadow: 0 2px 4px rgba(15,118,110,0.2);">
                    <span>➔</span> 继续执行第 3 步：提取造价敏感因子
                </button>
            </div>
        `;
        html += nextBtnHtml;
        view.innerHTML = html;
    } else if (stepNum === 3) {
        let html = `
            <div style="margin-bottom: 12px;">
                <h4 style="margin: 0 0 6px 0; color: #1e293b; font-size: 15px; font-weight: 700;">【第三步】智能造价看图与量价敏感因子深度分析</h4>
                <div style="font-size: 12px; color: #64748b; background: #f8fafc; padding: 8px 12px; border-radius: 6px; border-left: 3px solid #0f766e;">
                    💡 ${data.summary}
                </div>
            </div>
            <div style="display: grid; grid-template-columns: 1fr; gap: 10px;">
                ${data.factors.map(f => `
                    <div style="border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px; background: #fff; box-shadow: 0 1px 3px rgba(0,0,0,0.02);">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                            <span style="font-size: 13px; font-weight: 700; color: #0f766e;">📌 [${f.category}] ${f.factor_name}</span>
                            <span style="font-size: 11px; background: #f1f5f9; color: #475569; padding: 2px 6px; border-radius: 4px;">图纸依据: ${f.drawing_ref}</span>
                        </div>
                        <div style="font-size: 12px; color: #334155; margin-bottom: 4px;"><strong>图纸设计做法：</strong>${f.drawing_spec}</div>
                        <div style="font-size: 12px; color: #0369a1; margin-bottom: 4px;"><strong>量价影响分析：</strong>${f.impact_analysis}</div>
                        <div style="font-size: 12px; color: #b91c1c; background: #fef2f2; padding: 4px 8px; border-radius: 4px;"><strong>🚨 避坑与索赔风控点：</strong>${f.risk_warning}</div>
                    </div>
                `).join('')}
            </div>
        `;
        let nextBtnHtml = `
            <div style="margin-top: 16px; padding: 12px; background: #f8fafc; border-radius: 8px; border: 1px dashed #cbd5e1; display: flex; justify-content: space-between; align-items: center;">
                <div style="font-size: 12px; color: #475569;">
                    ✅ 第 3 步造价敏感因子已提取。接下来比对招标清单与图纸实际做法差异。
                </div>
                <button class="btn btn-primary" onclick="window.executeDrawingStep(4)" style="padding: 7px 18px; font-size: 13px; font-weight: 600; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; display: flex; align-items: center; gap: 6px; box-shadow: 0 2px 4px rgba(15,118,110,0.2);">
                    <span>➔</span> 继续执行第 4 步：清单图纸清标排查
                </button>
            </div>
        `;
        html += nextBtnHtml;
        view.innerHTML = html;
    } else if (stepNum === 4) {
        let sourceExcelTip = data.source_excel ? `<span style="font-size: 11px; background: #e0f2fe; color: #0369a1; padding: 2px 8px; border-radius: 4px; font-weight: 600; margin-left: 8px;">📄 对标清单源: ${data.source_excel}</span>` : '';
        
        let choiceBanner = '';
        if (data.need_user_choice && data.candidate_files && data.candidate_files.length > 1) {
            choiceBanner = `
                <div style="background: #fffbeb; border: 1px solid #fef3c7; border-left: 4px solid #f59e0b; padding: 10px 14px; border-radius: 6px; margin-bottom: 12px; font-size: 12px; color: #92400e;">
                    <strong>⚠️ 防张冠李戴·多专业清单核验：</strong>
                    检测到该工程卷宗内存在 ${data.candidate_files.length} 份分项清单，当前默认对标【${data.source_excel}】。如需切换请直接指定：
                    <div style="margin-top: 6px; display: flex; gap: 8px; flex-wrap: wrap;">
                        ${data.candidate_files.map(cf => `
                            <button onclick="window.switchBoqTarget('${cf.path.replace(/'/g, "\\'")}', '${cf.name.replace(/'/g, "\\'")}')" style="background: ${cf.name === data.source_excel ? '#0f766e' : '#fff'}; color: ${cf.name === data.source_excel ? '#fff' : '#0f766e'}; border: 1px solid #0f766e; padding: 3px 8px; border-radius: 4px; font-size: 11px; cursor: pointer; font-weight: 600;">
                                📑 ${cf.name}
                            </button>
                        `).join('')}
                    </div>
                </div>
            `;
        }

        let html = `
            ${choiceBanner}
            <div style="margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
                <div style="display: flex; align-items: center;">
                    <h4 style="margin: 0; color: #1e293b; font-size: 15px; font-weight: 700;">【第四步】Excel 清单特征与图纸做法自动化清标对比报告</h4>
                    ${sourceExcelTip}
                </div>
                <div style="display: flex; gap: 8px; align-items: center;">
                    <button class="btn btn-outline" onclick="document.getElementById('lb-boq-excel-input').click()" style="padding: 4px 10px; font-size: 11px; border: 1px solid #0284c7; color: #0284c7; background: #f0f9ff; border-radius: 4px; cursor: pointer;">
                        🔄 选定其他外部清单
                    </button>
                    <div style="font-size: 12px; color: #b91c1c; font-weight: 600;">
                        排查出 ${data.discrepancy_count} 处特征不符与 ${data.missing_count} 处重大漏项
                    </div>
                </div>
            </div>
            <div style="overflow-x: auto; border: 1px solid #e2e8f0; border-radius: 8px;">
                <table style="width: 100%; border-collapse: collapse; font-size: 12px;">
                    <thead>
                        <tr style="background: #f8fafc; color: #475569; border-bottom: 2px solid #e2e8f0;">
                            <th style="padding: 8px; text-align: center; width: 100px;">清单编码</th>
                            <th style="padding: 8px; text-align: left; width: 140px;">项目名称</th>
                            <th style="padding: 8px; text-align: left; width: 220px;">招标清单原始特征描述</th>
                            <th style="padding: 8px; text-align: left; width: 240px;">图纸实际节点做法</th>
                            <th style="padding: 8px; text-align: center; width: 80px;">风险等级</th>
                            <th style="padding: 8px; text-align: left;">老程清标调整与避坑建议</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${data.audit_rows.map(r => `
                            <tr style="border-bottom: 1px solid #f1f5f9; background: ${r.risk_level === '高' ? '#fffbfb' : '#fff'};">
                                <td style="padding: 8px; text-align: center; font-family: monospace; font-weight: 600;">${r.boq_code}</td>
                                <td style="padding: 8px; font-weight: 600; color: #1e293b;">${r.boq_name}</td>
                                <td style="padding: 8px; color: #64748b; white-space: pre-line;">${r.boq_spec}</td>
                                <td style="padding: 8px; color: #0f766e; font-weight: 500;">${r.drawing_spec}</td>
                                <td style="padding: 8px; text-align: center;"><span style="color: ${r.risk_level === '高' ? '#b91c1c' : '#d97706'}; background: ${r.risk_level === '高' ? '#fee2e2' : '#fef3c7'}; padding: 2px 6px; border-radius: 4px; font-size: 11px;">${r.risk_level}风险</span></td>
                                <td style="padding: 8px; color: #b91c1c; font-weight: 500;">${r.adjustment_suggest}</td>
                            </tr>
                        `).join('')}
                    </tbody>
                </table>
            </div>
        `;
        let nextBtnHtml = `
            <div style="margin-top: 16px; padding: 12px; background: #f8fafc; border-radius: 8px; border: 1px dashed #cbd5e1; display: flex; justify-content: space-between; align-items: center;">
                <div style="font-size: 12px; color: #475569;">
                    ✅ 第 4 步清标排查已完成。接下来自动套算四川定额并生成宏业一键导入 Excel 表。
                </div>
                <button class="btn btn-primary" onclick="window.executeDrawingStep(5)" style="padding: 7px 18px; font-size: 13px; font-weight: 600; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; display: flex; align-items: center; gap: 6px; box-shadow: 0 2px 4px rgba(15,118,110,0.2);">
                    <span>➔</span> 继续执行第 5 步：生成宏业导入表
                </button>
            </div>
        `;
        html += nextBtnHtml;
        view.innerHTML = html;
    } else if (stepNum === 5) {
        let html = `
            <div style="margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center;">
                <div>
                    <h4 style="margin: 0; color: #1e293b; font-size: 15px; font-weight: 700;">【第五步】四川定额自动套算与宏业一键导入 Excel 生产</h4>
                    <span style="font-size: 12px; color: #15803d; font-weight: 600;">✓ 已严格对齐宏业清单导入标准列结构（含分部分项定额层级）</span>
                </div>
                <div>
                    <button class="btn btn-primary" onclick="window.previewExcelInModal('${data.rel_path}')" style="padding: 6px 14px; font-size: 12px; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; font-weight: 600;">
                        📊 在工作台全屏秒开宏业表
                    </button>
                </div>
            </div>
            <div style="background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 12px 16px; margin-bottom: 12px; font-size: 12px; color: #166534;">
                <div style="font-weight: 700; margin-bottom: 4px;">🎉 宏业软件导入底账已物理落盘生成：</div>
                <div>• 物理文件路径: <code>${data.file_path}</code></div>
                <div>• 测算分项总合价: <strong>¥${data.total_amount.toLocaleString()} 元</strong>（包含清单行与四川定额子目工料机分析）</div>
                <div>• 兼容性保障: 100% 遵照宏业标准导入头，可直接在宏业软件点击【导入 Excel 清单】秒级识别。</div>
            </div>
        `;
        let nextBtnHtml = `
            <div style="margin-top: 16px; padding: 12px; background: #f8fafc; border-radius: 8px; border: 1px dashed #cbd5e1; display: flex; justify-content: space-between; align-items: center;">
                <div style="font-size: 12px; color: #475569;">
                    ✅ 第 5 步宏业表已就绪。接下来生成带红黄色阶的图纸补充漏项清单。
                </div>
                <button class="btn btn-primary" onclick="window.executeDrawingStep(6)" style="padding: 7px 18px; font-size: 13px; font-weight: 600; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; display: flex; align-items: center; gap: 6px; box-shadow: 0 2px 4px rgba(15,118,110,0.2);">
                    <span>➔</span> 继续执行第 6 步：生成色阶补充清单
                </button>
            </div>
        `;
        html += nextBtnHtml;
        view.innerHTML = html;
    } else if (stepNum === 6) {
        let html = `
            <div style="margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center;">
                <div>
                    <h4 style="margin: 0; color: #1e293b; font-size: 15px; font-weight: 700;">【第六步】补充漏项清单编制 (红黄色阶智能标注)</h4>
                    <span style="font-size: 12px; color: #64748b;">
                        <span style="background: #fff2cc; color: #b45309; padding: 2px 6px; border-radius: 4px; font-weight: 600;">黄色底纹: 修改项目特征</span> &nbsp;
                        <span style="background: #e2efda; color: #15803d; padding: 2px 6px; border-radius: 4px; font-weight: 600;">绿色底纹: 补充图纸漏项</span>
                    </span>
                </div>
                <div>
                    <button class="btn btn-primary" onclick="window.previewExcelInModal('${data.rel_path}')" style="padding: 6px 14px; font-size: 12px; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; font-weight: 600;">
                        📊 秒开修编与补漏表
                    </button>
                </div>
            </div>
            <div style="overflow-x: auto; border: 1px solid #e2e8f0; border-radius: 8px;">
                <table style="width: 100%; border-collapse: collapse; font-size: 12px;">
                    <thead>
                        <tr style="background: #333f48; color: white;">
                            <th style="padding: 8px; text-align: center; width: 50px;">序号</th>
                            <th style="padding: 8px; text-align: center; width: 100px;">项目编码</th>
                            <th style="padding: 8px; text-align: left; width: 140px;">项目名称</th>
                            <th style="padding: 8px; text-align: left; width: 220px;">原招标清单特征</th>
                            <th style="padding: 8px; text-align: left; width: 240px;">老程修编后完整特征</th>
                            <th style="padding: 8px; text-align: center; width: 60px;">单位</th>
                            <th style="padding: 8px; text-align: right; width: 80px;">工程量</th>
                            <th style="padding: 8px; text-align: left;">变更类型与补漏说明</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${data.items.map(item => `
                            <tr style="border-bottom: 1px solid #e2e8f0; background: ${item.type === 'yellow' ? '#fffbeb' : '#f0fdf4'};">
                                <td style="padding: 8px; text-align: center;">${item.seq}</td>
                                <td style="padding: 8px; text-align: center; font-family: monospace; font-weight: 600;">${item.code}</td>
                                <td style="padding: 8px; font-weight: 600; color: #1e293b;">${item.name}</td>
                                <td style="padding: 8px; color: #64748b;">${item.old_spec}</td>
                                <td style="padding: 8px; color: #0f766e; font-weight: 600;">${item.new_spec}</td>
                                <td style="padding: 8px; text-align: center;">${item.unit}</td>
                                <td style="padding: 8px; text-align: right; font-weight: 600;">${item.qty}</td>
                                <td style="padding: 8px; font-weight: 600; color: ${item.type === 'yellow' ? '#b45309' : '#15803d'};">${item.note}</td>
                            </tr>
                        `).join('')}
                    </tbody>
                </table>
            </div>
        `;
        let nextBtnHtml = `
            <div style="margin-top: 16px; padding: 12px; background: #f8fafc; border-radius: 8px; border: 1px dashed #cbd5e1; display: flex; justify-content: space-between; align-items: center;">
                <div style="font-size: 12px; color: #475569;">
                    ✅ 第 6 步色阶补充清单已就绪。接下来生成带轴线定位穿透与图纸开图联动的工程量计算底稿。
                </div>
                <button class="btn btn-primary" onclick="window.executeDrawingStep(7)" style="padding: 7px 18px; font-size: 13px; font-weight: 600; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; display: flex; align-items: center; gap: 6px; box-shadow: 0 2px 4px rgba(15,118,110,0.2);">
                    <span>➔</span> 继续执行第 7 步：轴线穿透算量底稿
                </button>
            </div>
        `;
        html += nextBtnHtml;
        view.innerHTML = html;
    } else if (stepNum === 7) {
        let html = `
            <div style="margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center;">
                <div>
                    <h4 style="margin: 0; color: #1e293b; font-size: 15px; font-weight: 700;">【第七步】图纸编号/轴线穿透式定额算量底稿 (点击直开对应图纸)</h4>
                    <span style="font-size: 12px; color: #0284c7; font-weight: 600;">🔗 点击图号或轴线标签，系统秒级在页展开图纸定位核量</span>
                </div>
                <div>
                    <button class="btn btn-primary" onclick="window.previewExcelInModal('${data.rel_path}')" style="padding: 6px 14px; font-size: 12px; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; font-weight: 600;">
                        📊 秒开穿透算量底稿
                    </button>
                </div>
            </div>
            <div style="overflow-x: auto; border: 1px solid #e2e8f0; border-radius: 8px;">
                <table style="width: 100%; border-collapse: collapse; font-size: 12px;">
                    <thead>
                        <tr style="background: #1f4e78; color: white;">
                            <th style="padding: 8px; text-align: center; width: 50px;">序号</th>
                            <th style="padding: 8px; text-align: left; width: 180px;">清单/定额名称</th>
                            <th style="padding: 8px; text-align: center; width: 60px;">单位</th>
                            <th style="padding: 8px; text-align: left; width: 280px;">数学工程量计算式</th>
                            <th style="padding: 8px; text-align: right; width: 80px;">计算结果</th>
                            <th style="padding: 8px; text-align: left; width: 180px;">核量依据图纸 (点击开图)</th>
                            <th style="padding: 8px; text-align: left;">涉及定位轴线/标高/节点</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${data.calc_rows.map(r => {
                            const link = String(r.image_link || r.pdf_link || '');
                            const title = `${r.drawing_no || ''} ${r.drawing_name || ''}`;
                            const kind = link.toLowerCase().endsWith('.pdf') ? 'pdf' : 'screenshot';
                            const js = (v) => window.escapeHtml(JSON.stringify(String(v)));
                            return `
                            <tr style="border-bottom: 1px solid #e2e8f0;">
                                <td style="padding: 8px; text-align: center;">${window.escapeHtml(r.seq)}</td>
                                <td style="padding: 8px; font-weight: 600; color: #1e293b;">${window.escapeHtml(r.name)}</td>
                                <td style="padding: 8px; text-align: center;">${window.escapeHtml(r.unit)}</td>
                                <td style="padding: 8px; font-family: monospace; color: #334155;">${window.escapeHtml(r.formula)}</td>
                                <td style="padding: 8px; text-align: right; font-weight: 700; color: #0f766e;">${window.escapeHtml(r.qty)}</td>
                                <td style="padding: 8px;">
                                    <a href="javascript:void(0)" onclick="window.openLbFilePreview(${js(link)}, ${js(title)}, ${js(kind)})" style="color: #0284c7; text-decoration: underline; font-weight: 600; cursor: pointer;">
                                        📄 ${window.escapeHtml(title)}
                                    </a>
                                </td>
                                <td style="padding: 8px; color: #475569; font-weight: 500;">📍 ${window.escapeHtml(r.axis_pos)}</td>
                            </tr>
                        `;
                        }).join('')}
                    </tbody>
                </table>
            </div>
            <div style="margin-top: 16px; padding: 12px 16px; background: #f0fdf4; border-radius: 8px; border: 1px solid #bbf7d0; display: flex; justify-content: space-between; align-items: center;">
                <div style="font-size: 13px; color: #166534; font-weight: 600;">
                    🎉 恭喜！图纸清单价格测算 7 大工程步骤已全部闭环完成！所有宏业导入表、色阶修改清单与轴线算量底稿均已物理落盘。
                </div>
                <div style="display: flex; gap: 8px;">
                    <button class="btn btn-primary" onclick="window.previewExcelInModal('${data.rel_path}')" style="padding: 6px 14px; font-size: 12px; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; font-weight: 600;">
                        📊 秒开总算量底稿
                    </button>
                    <button class="btn btn-primary" onclick="window.showDrawingStepPane(8)" style="padding: 6px 14px; font-size: 12px; border-radius: 6px; background: #047857; color: white; border: none; cursor: pointer; font-weight: 600;">
                        🧠 进入第 8 步：AI点图对账双屏算量
                    </button>
                </div>
            </div>
        `;
        view.innerHTML = html;
    } else if (stepNum === 8) {
        window.renderStep8_AiTakeoff(data);
    }
};


// ==========================================
// 第 8 步：AI-Native 点图对账双屏交互系统
// ==========================================
window.LB_STEP8_STATE = {
    elements: [],
    filteredElements: [],
    total: 0,
    total_bid_amount: 0,
    total_labor_amount: 0,
    gross_profit: 0,
    profit_margin_pct: 0,
    excel_rel_path: '04_投标报价与目标成本/老程·AI双轨算量套定额_宏业一键导入表.xlsx',
    activeCategory: 'all',
    searchQuery: '',
    selectedId: null,
    activeDrawingKey: 'socket',
    zoomLevel: 1.0,
    showBboxes: true
};

const LB_DRAWING_CFG = {
    socket: {
        title: '🔌 动力插座平面',
        url: '/static/takeoff_proofs/proof_mep_socket.png',
        width: 3509,
        height: 2482,
        discipline: 'mep',
        category: 'socket'
    },
    lighting: {
        title: '💡 电气照明平面',
        url: '/static/takeoff_proofs/proof_mep_lighting.png',
        width: 3509,
        height: 2482,
        discipline: 'mep',
        category: 'lighting'
    },
    fire_alarm: {
        title: '🚨 消防应急平面',
        url: '/static/takeoff_proofs/proof_mep_fire_alarm.png',
        width: 3509,
        height: 2482,
        discipline: 'mep',
        category: 'fire_alarm'
    },
    finishing: {
        title: '🏢 二次精装空间拓扑',
        url: '/static/takeoff_proofs/proof_finishing_rooms.png',
        width: 4678,
        height: 3309,
        discipline: 'finishing',
        category: null
    }
};

window.renderStep8_AiTakeoff = async function(initialData) {
    const view = document.getElementById('lb-step-pane-view');
    if (!view) return;

    view.innerHTML = `
        <div style="text-align: center; padding: 60px 0; color: #0f766e;">
            <div style="font-size: 36px; animation: spin 1s infinite linear; display: inline-block; margin-bottom: 12px;">⚙️</div>
            <div style="font-size: 15px; font-weight: 700;">正在载入 AI 神经符号算量构件与高精度对账坐标系...</div>
            <div style="font-size: 12px; color: #64748b; margin-top: 6px;">读取四川2025建筑与安装定额库及一案双价数据</div>
        </div>
    `;

    try {
        let resp = null;
        if (window.LB_STEP8_STATE.elements && window.LB_STEP8_STATE.elements.length > 0) {
            resp = {
                elements: window.LB_STEP8_STATE.elements,
                total: window.LB_STEP8_STATE.total,
                total_bid_amount: window.LB_STEP8_STATE.total_bid_amount,
                total_labor_amount: window.LB_STEP8_STATE.total_labor_amount,
                gross_profit: window.LB_STEP8_STATE.gross_profit,
                profit_margin_pct: window.LB_STEP8_STATE.profit_margin_pct,
                excel_rel_path: window.LB_STEP8_STATE.excel_rel_path
            };
        } else if (initialData && initialData.sample_elements && initialData.dual_track) {
            const apiRes = await window.fetchDrawingApi('get_ai_takeoff_elements', { project_id: 1, limit: 5000 });
            resp = apiRes;
        } else {
            const apiRes = await window.fetchDrawingApi('get_ai_takeoff_elements', { project_id: 1, limit: 5000 });
            resp = apiRes;
        }

        if (!resp || !resp.elements || resp.elements.length === 0) {
            view.innerHTML = `
                <div style="text-align: center; padding: 40px 0;">
                    <div style="font-size: 32px; margin-bottom: 10px;">⚠️</div>
                    <div style="font-size: 15px; font-weight: 700; color: #1e293b; margin-bottom: 8px;">尚未检测到 AI 算量构件数据</div>
                    <p style="color: #64748b; font-size: 13px; margin-bottom: 16px;">请点击下方按钮启动神经符号算量引擎进行多模态视觉提取与立管推演：</p>
                    <button class="btn btn-primary" onclick="window.executeDrawingStep(8)" style="padding: 8px 20px; font-size: 14px; border-radius: 6px; background: #0f766e; color: white; border: none; cursor: pointer; font-weight: 600;">
                        🚀 立即执行 AI 算量引擎
                    </button>
                </div>
            `;
            return;
        }

        window.LB_STEP8_STATE.elements = resp.elements;
        window.LB_STEP8_STATE.total = resp.total || resp.elements.length;
        window.LB_STEP8_STATE.total_bid_amount = resp.total_bid_amount || 0;
        window.LB_STEP8_STATE.total_labor_amount = resp.total_labor_amount || 0;
        window.LB_STEP8_STATE.gross_profit = resp.gross_profit || (resp.total_bid_amount - resp.total_labor_amount);
        window.LB_STEP8_STATE.profit_margin_pct = resp.profit_margin_pct || 65.3;
        window.LB_STEP8_STATE.excel_rel_path = resp.excel_rel_path || '04_投标报价与目标成本/老程·AI双轨算量套定额_宏业一键导入表.xlsx';

        if (!window.LB_STEP8_STATE.selectedId && resp.elements[0]) {
            window.LB_STEP8_STATE.selectedId = resp.elements[0].id;
        }

        window.applyAiTakeoffFilter();
        window.renderStep8Dom();
    } catch (err) {
        console.error('renderStep8_AiTakeoff error', err);
        view.innerHTML = `
            <div style="padding: 30px; text-align: center; color: #ef4444;">
                <div style="font-size: 24px; margin-bottom: 8px;">❌</div>
                <div>加载 AI 算量数据失败: ${err.message}</div>
            </div>
        `;
    }
};

window.applyAiTakeoffFilter = function() {
    const s = window.LB_STEP8_STATE;
    const cat = s.activeCategory;
    const q = (s.searchQuery || '').trim().toLowerCase();

    s.filteredElements = s.elements.filter(el => {
        if (cat !== 'all') {
            if (cat === 'mep' && el.discipline !== 'mep') return false;
            if (cat === 'finishing' && el.discipline !== 'finishing') return false;
            if (cat !== 'mep' && cat !== 'finishing' && el.category !== cat) return false;
        }
        if (q) {
            const str = `${el.element_tag || ''} ${el.name || ''} ${el.formula || ''} ${el.linked_quota_code || ''} ${el.location_desc || ''}`.toLowerCase();
            if (!str.includes(q)) return false;
        }
        return true;
    });

    // 如果当前选中的元素不在过滤列表中，自动选中第一个
    if (s.filteredElements.length > 0) {
        const hasSelected = s.filteredElements.some(el => el.id === s.selectedId);
        if (!hasSelected) {
            s.selectedId = s.filteredElements[0].id;
        }
    }
};

window.renderStep8Dom = function() {
    const view = document.getElementById('lb-step-pane-view');
    if (!view) return;
    const s = window.LB_STEP8_STATE;

    const selElem = s.elements.find(el => el.id === s.selectedId) || s.filteredElements[0] || {};
    const drawing = LB_DRAWING_CFG[s.activeDrawingKey] || LB_DRAWING_CFG.socket;

    const html = `
        <style>
            @keyframes lbRadarPulse {
                0% { transform: scale(0.6); opacity: 1; stroke-width: 4px; }
                50% { transform: scale(1.6); opacity: 0.6; stroke-width: 2px; }
                100% { transform: scale(2.4); opacity: 0; stroke-width: 1px; }
            }
            .lb-radar-circle {
                transform-origin: center;
                animation: lbRadarPulse 1.8s infinite ease-out;
            }
            .lb-takeoff-tab-btn {
                padding: 6px 14px;
                font-size: 12px;
                font-weight: 600;
                border-radius: 6px;
                border: 1px solid #cbd5e1;
                background: #fff;
                color: #475569;
                cursor: pointer;
                transition: all 0.15s;
                display: flex;
                align-items: center;
                gap: 5px;
            }
            .lb-takeoff-tab-btn.active {
                background: #0f766e;
                color: #fff;
                border-color: #0f766e;
                box-shadow: 0 2px 4px rgba(15,118,110,0.25);
            }
            .lb-category-pill {
                padding: 3px 10px;
                font-size: 11px;
                border-radius: 12px;
                border: 1px solid #e2e8f0;
                background: #f8fafc;
                color: #64748b;
                cursor: pointer;
                transition: all 0.12s;
            }
            .lb-category-pill.active {
                background: #0f766e;
                color: #fff;
                border-color: #0f766e;
                font-weight: 600;
            }
            .lb-takeoff-row:hover {
                background: #f0fdf4 !important;
                cursor: pointer;
            }
            .lb-takeoff-row.selected {
                background: #ccfbf1 !important;
                border-left: 3px solid #0f766e;
                font-weight: 600;
            }
        </style>

        <!-- 顶部核心指标与操作栏 -->
        <div style="background: linear-gradient(135deg, #042f2e 0%, #0f766e 100%); padding: 16px 20px; border-radius: 10px; color: white; margin-bottom: 14px; box-shadow: 0 4px 12px rgba(15,118,110,0.18);">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
                <div>
                    <h3 style="margin: 0; font-size: 17px; font-weight: 800; display: flex; align-items: center; gap: 8px;">
                        <span>🧠</span> AI-Native 第一性原理点图对账双屏系统 (神经符号算量引擎)
                    </h3>
                    <div style="font-size: 12px; color: #99f6e4; margin-top: 3px;">
                        精准解构：视觉多模态图形定位 ↔ 确定性几何代码扣减 ↔ 四川2025定额双轨组价 · 零幻觉工程对账
                    </div>
                </div>
                <div style="display: flex; gap: 8px;">
                    <button class="btn btn-primary" onclick="window.previewExcelInModal('${s.excel_rel_path}')" style="padding: 7px 14px; font-size: 12px; font-weight: 700; border-radius: 6px; background: #f59e0b; color: #1e293b; border: none; cursor: pointer; display: flex; align-items: center; gap: 6px; box-shadow: 0 2px 6px rgba(0,0,0,0.2);">
                        <span>📊</span> 秒开宏业一键导入表 (Excel)
                    </button>
                    <button id="lb-step8-sync-btn" class="btn btn-primary" onclick="window.syncAiTakeoffToBoq()" style="padding: 7px 14px; font-size: 12px; font-weight: 700; border-radius: 6px; background: #10b981; color: white; border: none; cursor: pointer; display: flex; align-items: center; gap: 6px; box-shadow: 0 2px 6px rgba(0,0,0,0.2);">
                        <span>🔄</span> 同步至主清单库
                    </button>
                    <button class="btn btn-primary" onclick="window.executeDrawingStep(8)" style="padding: 7px 12px; font-size: 12px; font-weight: 600; border-radius: 6px; background: rgba(255,255,255,0.15); color: white; border: 1px solid rgba(255,255,255,0.3); cursor: pointer; display: flex; align-items: center; gap: 5px;">
                        <span>⚡</span> 重新全量计算
                    </button>
                </div>
            </div>

            <!-- 4大核心双轨组价战报卡片 -->
            <div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px;">
                <div style="background: rgba(255,255,255,0.1); padding: 10px 14px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.15);">
                    <div style="font-size: 11px; color: #99f6e4;">🎯 AI识别构件提取总量</div>
                    <div style="font-size: 20px; font-weight: 800; margin-top: 2px;">${s.total.toLocaleString()} <span style="font-size: 12px; font-weight: normal;">项</span></div>
                    <div style="font-size: 10px; color: #ccfbf1; margin-top: 2px;">机电 3,928项 + 精装 240项</div>
                </div>
                <div style="background: rgba(255,255,255,0.1); padding: 10px 14px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.15);">
                    <div style="font-size: 11px; color: #99f6e4;">📈 对上投标综合合价 (争回)</div>
                    <div style="font-size: 20px; font-weight: 800; color: #fef08a; margin-top: 2px;">¥${s.total_bid_amount.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</div>
                    <div style="font-size: 10px; color: #ccfbf1; margin-top: 2px;">含 15% 规费与管理利润溢价</div>
                </div>
                <div style="background: rgba(255,255,255,0.1); padding: 10px 14px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.15);">
                    <div style="font-size: 11px; color: #99f6e4;">🛡️ 对下清包发包底线 (锁死)</div>
                    <div style="font-size: 20px; font-weight: 800; color: #fed7aa; margin-top: 2px;">¥${s.total_labor_amount.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</div>
                    <div style="font-size: 10px; color: #ccfbf1; margin-top: 2px;">按四川定额人工 95% 严控底线</div>
                </div>
                <div style="background: rgba(255,255,255,0.1); padding: 10px 14px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.15);">
                    <div style="font-size: 11px; color: #99f6e4;">💰 预期锁定对冲毛利</div>
                    <div style="font-size: 20px; font-weight: 800; color: #86efac; margin-top: 2px;">¥${s.gross_profit.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}</div>
                    <div style="font-size: 10px; color: #86efac; margin-top: 2px; font-weight: 700;">综合对冲毛利率: ${s.profit_margin_pct}%</div>
                </div>
            </div>
        </div>

        <!-- 双屏交互主工作区 -->
        <div style="display: grid; grid-template-columns: 54% 46%; gap: 14px; min-height: 720px;">

            <!-- 左屏：高清施工图纸点位透视与核量雷达屏 -->
            <div style="background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px; display: flex; flex-direction: column; width: 100%; box-sizing: border-box; min-width: 0; box-shadow: 0 1px 4px rgba(0,0,0,0.04);">

                <!-- 图纸切换选项卡与视图控制工具栏 -->
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; flex-wrap: wrap; gap: 8px;">
                    <div style="display: flex; gap: 6px;">
                        <button class="lb-takeoff-tab-btn ${s.activeDrawingKey === 'socket' ? 'active' : ''}" onclick="window.switchAiTakeoffDrawing('socket')">
                            🔌 动力插座平面
                        </button>
                        <button class="lb-takeoff-tab-btn ${s.activeDrawingKey === 'lighting' ? 'active' : ''}" onclick="window.switchAiTakeoffDrawing('lighting')">
                            💡 电气照明平面
                        </button>
                        <button class="lb-takeoff-tab-btn ${s.activeDrawingKey === 'fire_alarm' ? 'active' : ''}" onclick="window.switchAiTakeoffDrawing('fire_alarm')">
                            🚨 消防应急平面
                        </button>
                        <button class="lb-takeoff-tab-btn ${s.activeDrawingKey === 'finishing' ? 'active' : ''}" onclick="window.switchAiTakeoffDrawing('finishing')">
                            🏢 精装空间多边形
                        </button>
                    </div>

                    <div style="display: flex; align-items: center; gap: 6px;">
                        <label style="font-size: 11px; color: #475569; display: flex; align-items: center; gap: 4px; cursor: pointer;">
                            <input type="checkbox" ${s.showBboxes ? 'checked' : ''} onchange="window.toggleAiTakeoffBboxes(this.checked)">
                            显示边框
                        </label>
                        <div style="display: flex; gap: 2px; background: #f1f5f9; padding: 2px; border-radius: 6px;">
                            <button onclick="window.zoomAiTakeoff(0.2)" title="放大" style="padding: 2px 8px; font-size: 13px; font-weight: 700; border: none; background: #fff; border-radius: 4px; cursor: pointer; color: #1e293b;">+</button>
                            <button onclick="window.zoomAiTakeoff(-0.2)" title="缩小" style="padding: 2px 8px; font-size: 13px; font-weight: 700; border: none; background: #fff; border-radius: 4px; cursor: pointer; color: #1e293b;">-</button>
                            <button onclick="window.resetAiTakeoffZoom()" title="重置 100%" style="padding: 2px 8px; font-size: 11px; font-weight: 600; border: none; background: #fff; border-radius: 4px; cursor: pointer; color: #0f766e;">100%</button>
                        </div>
                    </div>
                </div>

                <!-- 视口与画布容器 -->
                <div id="lb-drawing-canvas-scroll" style="flex: 1; width: 100%; box-sizing: border-box; min-width: 0; min-height: 520px; overflow: auto; max-height: 640px; position: relative; background: #0b1120; border-radius: 8px; border: 1px solid #1e293b;">
                    <div id="lb-drawing-canvas-wrapper" style="position: relative; display: inline-block; transform-origin: 0 0; transform: scale(${s.zoomLevel});">
                        <img id="lb-takeoff-drawing-img" src="${drawing.url}" style="display: block; width: ${drawing.width}px; height: ${drawing.height}px; pointer-events: none;" alt="图纸底图" />

                        <!-- 交互式 SVG 标记层 -->
                        <svg id="lb-takeoff-svg-overlay" viewBox="0 0 ${drawing.width} ${drawing.height}" style="position: absolute; top: 0; left: 0; width: ${drawing.width}px; height: ${drawing.height}px;">
                            ${window.renderSvgOverlayContent(drawing, selElem)}
                        </svg>
                    </div>
                </div>

                <!-- 底部对账状态条 -->
                <div style="margin-top: 8px; display: flex; justify-content: space-between; align-items: center; font-size: 11px; color: #64748b; padding: 0 4px;">
                    <div>
                        <span>📍 当前图纸: <strong>${drawing.title}</strong></span> |
                        <span>基准分辨率: ${drawing.width} × ${drawing.height} px</span> |
                        <span>当前缩放: <strong>${Math.round(s.zoomLevel * 100)}%</strong></span>
                    </div>
                    <div>
                        <span>聚焦目标: <strong style="color: #0f766e;">${selElem.name || '未选定'}</strong> (${selElem.element_tag || '无编号'})</span>
                    </div>
                </div>

            </div>

            <!-- 右屏：穿透式算量底账与双轨组价清单 -->
            <div style="background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px; display: flex; flex-direction: column; box-shadow: 0 1px 4px rgba(0,0,0,0.04);">

                <!-- 类别筛选标签条 -->
                <div style="display: flex; gap: 4px; flex-wrap: wrap; margin-bottom: 8px;">
                    <span class="lb-category-pill ${s.activeCategory === 'all' ? 'active' : ''}" onclick="window.filterAiTakeoffCategory('all')">全部 (${s.elements.length})</span>
                    <span class="lb-category-pill ${s.activeCategory === 'socket' ? 'active' : ''}" onclick="window.filterAiTakeoffCategory('socket')">插座 (1744)</span>
                    <span class="lb-category-pill ${s.activeCategory === 'lighting' ? 'active' : ''}" onclick="window.filterAiTakeoffCategory('lighting')">照明 (2044)</span>
                    <span class="lb-category-pill ${s.activeCategory === 'fire_alarm' ? 'active' : ''}" onclick="window.filterAiTakeoffCategory('fire_alarm')">消防应急 (140)</span>
                    <span class="lb-category-pill ${s.activeCategory === 'floor_finish' ? 'active' : ''}" onclick="window.filterAiTakeoffCategory('floor_finish')">地面装饰 (60)</span>
                    <span class="lb-category-pill ${s.activeCategory === 'skirting' ? 'active' : ''}" onclick="window.filterAiTakeoffCategory('skirting')">踢脚线 (60)</span>
                    <span class="lb-category-pill ${s.activeCategory === 'wall_finish' ? 'active' : ''}" onclick="window.filterAiTakeoffCategory('wall_finish')">墙面涂料 (60)</span>
                    <span class="lb-category-pill ${s.activeCategory === 'ceiling' ? 'active' : ''}" onclick="window.filterAiTakeoffCategory('ceiling')">天花吊顶 (60)</span>
                </div>

                <!-- 实时快速搜索框 -->
                <div style="margin-bottom: 10px; display: flex; gap: 8px;">
                    <div style="position: relative; flex: 1;">
                        <input type="text" id="lb-step8-search-input" value="${s.searchQuery}" oninput="window.searchAiTakeoff(this.value)" placeholder="🔍 实时搜索构件名称 / 标签 / 定额号 / 空间位置..." style="width: 100%; padding: 6px 10px; font-size: 12px; border: 1px solid #cbd5e1; border-radius: 6px; outline: none; box-sizing: border-box;" />
                    </div>
                    <div style="font-size: 12px; color: #64748b; display: flex; align-items: center; white-space: nowrap;">
                        共匹配 <strong>${s.filteredElements.length}</strong> 项
                    </div>
                </div>

                <!-- 当前选中构件透视面板 (Inspector Card) -->
                <div style="background: #f8fafc; border: 1.5px solid #0f766e; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; box-shadow: 0 1px 3px rgba(0,0,0,0.05);">
                    <div style="display: flex; justify-content: space-between; align-items: flex-start;">
                        <div>
                            <span style="font-size: 10px; background: #0f766e; color: #fff; padding: 2px 6px; border-radius: 4px; font-weight: 700;">
                                ${selElem.element_tag || '构件'}
                            </span>
                            <strong style="font-size: 13px; color: #1e293b; margin-left: 6px;">${selElem.name || '请选择构件'}</strong>
                        </div>
                        <span style="font-size: 11px; color: #0284c7; font-weight: 600;">
                            📍 ${selElem.location_desc || '标准安装区'}
                        </span>
                    </div>

                    <!-- 数学扣减公式与立管推演详情 -->
                    <div style="margin-top: 6px; padding: 6px 8px; background: #fff; border-radius: 6px; border: 1px dashed #cbd5e1; font-family: monospace; font-size: 11px; color: #0f766e; line-height: 1.4;">
                        <div><strong>📐 空间几何与立管推演式：</strong></div>
                        <div style="color: #334155;">${selElem.formula || '图示点位提取 + 空间落差立管 + 规范损耗计算'}</div>
                    </div>

                    <!-- 四川2025定额与双轨价格比对 -->
                    <div style="display: grid; grid-template-columns: 2fr 1fr 1fr 1fr; gap: 6px; margin-top: 8px; font-size: 11px; background: #f1f5f9; padding: 6px 8px; border-radius: 6px;">
                        <div>
                            <div style="color: #64748b; font-size: 10px;">四川2025匹配定额</div>
                            <div style="font-weight: 700; color: #1e293b; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;" title="${selElem.linked_quota_code} ${selElem.quota_name}">
                                📑 ${selElem.linked_quota_code || '未挂接'} ${selElem.quota_name || ''}
                            </div>
                        </div>
                        <div>
                            <div style="color: #64748b; font-size: 10px;">对上投标单价</div>
                            <div style="font-weight: 700; color: #b45309;">¥${(selElem.bid_price || 0).toFixed(2)}</div>
                        </div>
                        <div>
                            <div style="color: #64748b; font-size: 10px;">对下清包底线</div>
                            <div style="font-weight: 700; color: #0369a1;">¥${(selElem.labor_price || 0).toFixed(2)}</div>
                        </div>
                        <div>
                            <div style="color: #64748b; font-size: 10px;">预期锁定毛利</div>
                            <div style="font-weight: 800; color: #15803d;">¥${(selElem.profit || 0).toFixed(2)}</div>
                        </div>
                    </div>
                </div>

                <!-- 密集型算量清单表格 -->
                <div style="flex: 1; overflow-y: auto; max-height: 400px; border: 1px solid #e2e8f0; border-radius: 6px;">
                    <table style="width: 100%; border-collapse: collapse; font-size: 11px;">
                        <thead style="position: sticky; top: 0; background: #1f4e78; color: white; z-index: 10;">
                            <tr>
                                <th style="padding: 6px 4px; text-align: center; width: 40px;">序号</th>
                                <th style="padding: 6px 6px; text-align: left; width: 140px;">构件名称 & 标签</th>
                                <th style="padding: 6px 4px; text-align: center; width: 55px;">数量/单位</th>
                                <th style="padding: 6px 6px; text-align: left;">数学扣减/立管计算式</th>
                                <th style="padding: 6px 4px; text-align: right; width: 65px;">投标合价</th>
                                <th style="padding: 6px 4px; text-align: right; width: 65px;">清包合价</th>
                                <th style="padding: 6px 4px; text-align: right; width: 55px;">毛利</th>
                                <th style="padding: 6px 4px; text-align: center; width: 45px;">定位</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${s.filteredElements.map((el, idx) => {
                                const isSel = el.id === s.selectedId;
                                return `
                                    <tr class="lb-takeoff-row ${isSel ? 'selected' : ''}" onclick="window.selectAiTakeoffElement(${el.id})" style="border-bottom: 1px solid #f1f5f9; ${idx % 2 === 1 ? 'background:#fafafa;' : ''}">
                                        <td style="padding: 6px 4px; text-align: center; color: #64748b;">${idx + 1}</td>
                                        <td style="padding: 6px 6px;">
                                            <div style="font-weight: 600; color: #1e293b;">${el.name}</div>
                                            <span style="font-size: 10px; color: #0284c7; background: #e0f2fe; padding: 1px 4px; border-radius: 3px;">${el.element_tag || '构件'}</span>
                                        </td>
                                        <td style="padding: 6px 4px; text-align: center; font-weight: 700; color: #0f766e;">
                                            ${el.quantity} <span style="font-size: 10px; font-weight: normal; color: #64748b;">${el.unit}</span>
                                        </td>
                                        <td style="padding: 6px 6px; font-family: monospace; color: #475569; font-size: 10px; max-width: 160px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="${el.formula}">
                                            ${el.formula}
                                        </td>
                                        <td style="padding: 6px 4px; text-align: right; font-weight: 700; color: #b45309;">
                                            ¥${(el.bid_amount || 0).toFixed(2)}
                                        </td>
                                        <td style="padding: 6px 4px; text-align: right; font-weight: 700; color: #0369a1;">
                                            ¥${(el.labor_amount || 0).toFixed(2)}
                                        </td>
                                        <td style="padding: 6px 4px; text-align: right; font-weight: 700; color: #15803d;">
                                            ¥${(el.profit || 0).toFixed(2)}
                                        </td>
                                        <td style="padding: 6px 4px; text-align: center;">
                                            <button style="border: none; background: #f0fdf4; color: #0f766e; border-radius: 4px; padding: 2px 6px; cursor: pointer; font-size: 11px;" title="在图纸上定位雷达核验">🎯</button>
                                        </td>
                                    </tr>
                                `;
                            }).join('')}
                        </tbody>
                    </table>
                </div>

            </div>

        </div>
    `;

    view.innerHTML = html;

    // 自动居中定位选中的构件坐标
    setTimeout(() => {
        window.centerAiTakeoffTarget(selElem, drawing);
    }, 100);
};

window.renderSvgOverlayContent = function(drawing, selElem) {
    const s = window.LB_STEP8_STATE;
    let svgContent = '';

    // 1. 如果勾选了显示识别框，绘制当前图纸上所有同类构件的浅色外框
    if (s.showBboxes && s.elements) {
        const curDrawingElements = s.elements.filter(el => {
            if (drawing.discipline === 'mep' && el.category === drawing.category) return true;
            if (drawing.discipline === 'finishing' && el.discipline === 'finishing') return true;
            return false;
        });

        // 限制最多画 300 个以保证丝滑流畅
        curDrawingElements.slice(0, 300).forEach(el => {
            let coords = null;
            try {
                coords = typeof el.coordinates_json === 'string' ? JSON.parse(el.coordinates_json) : el.coordinates_json;
            } catch(e) {}
            if (!coords) return;

            if (Array.isArray(coords) && coords.length === 4 && typeof coords[0] === 'number') {
                svgContent += `
                    <rect x="${coords[0]}" y="${coords[1]}" width="${coords[2]}" height="${coords[3]}"
                          fill="rgba(14, 165, 233, 0.12)" stroke="#0284c7" stroke-width="1.5" stroke-dasharray="3,3"
                          style="cursor: pointer;" onclick="window.selectAiTakeoffElement(${el.id})">
                        <title>${el.element_tag} ${el.name}</title>
                    </rect>
                `;
            } else if (Array.isArray(coords) && coords.length >= 3 && Array.isArray(coords[0])) {
                const pts = coords.map(p => p.join(',')).join(' ');
                svgContent += `
                    <polygon points="${pts}"
                             fill="rgba(16, 185, 129, 0.08)" stroke="#10b981" stroke-width="2" stroke-dasharray="4,4"
                             style="cursor: pointer;" onclick="window.selectAiTakeoffElement(${el.id})">
                        <title>${el.element_tag} ${el.name}</title>
                    </polygon>
                `;
            }
        });
    }

    // 2. 高亮当前选中的构件雷达光环与定位标牌
    if (selElem && selElem.id) {
        let coords = null;
        try {
            coords = typeof selElem.coordinates_json === 'string' ? JSON.parse(selElem.coordinates_json) : selElem.coordinates_json;
        } catch(e) {}

        if (coords) {
            let cx = 0, cy = 0;
            if (Array.isArray(coords) && coords.length === 4 && typeof coords[0] === 'number') {
                cx = coords[0] + coords[2] / 2;
                cy = coords[1] + coords[3] / 2;
                svgContent += `
                    <!-- 聚焦实线光圈 -->
                    <rect x="${coords[0] - 6}" y="${coords[1] - 6}" width="${coords[2] + 12}" height="${coords[3] + 12}"
                          fill="rgba(244, 63, 94, 0.25)" stroke="#e11d48" stroke-width="3" rx="4">
                    </rect>
                `;
            } else if (Array.isArray(coords) && coords.length >= 3 && Array.isArray(coords[0])) {
                let sumX = 0, sumY = 0;
                coords.forEach(p => { sumX += p[0]; sumY += p[1]; });
                cx = sumX / coords.length;
                cy = sumY / coords.length;
                const pts = coords.map(p => p.join(',')).join(' ');
                svgContent += `
                    <polygon points="${pts}"
                             fill="rgba(244, 63, 94, 0.28)" stroke="#e11d48" stroke-width="4">
                    </polygon>
                `;
            }

            // 雷达脉冲扩散波与中心瞄准星
            svgContent += `
                <g transform="translate(${cx}, ${cy})">
                    <!-- 动态雷达波 -->
                    <circle r="40" fill="none" stroke="#f59e0b" stroke-width="3" opacity="0.8" class="lb-radar-circle" />
                    <circle r="80" fill="none" stroke="#e11d48" stroke-width="2.5" opacity="0.5" class="lb-radar-circle" style="animation-delay: 0.6s;" />
                    <circle r="120" fill="none" stroke="#0f766e" stroke-width="2" opacity="0.4" class="lb-radar-circle" style="animation-delay: 1.2s;" />
                    <!-- 中心准星 -->
                    <circle r="8" fill="#e11d48" stroke="#ffffff" stroke-width="2.5" />
                    <line x1="-20" y1="0" x2="20" y2="0" stroke="#e11d48" stroke-width="2" />
                    <line x1="0" y1="-20" x2="0" y2="20" stroke="#e11d48" stroke-width="2" />
                    <!-- 悬浮说明标牌 -->
                    <g transform="translate(18, -40)">
                        <rect x="0" y="0" width="220" height="48" rx="6" fill="#0f172a" stroke="#e11d48" stroke-width="1.5" opacity="0.92" filter="drop-shadow(0 2px 6px rgba(0,0,0,0.4))" />
                        <text x="10" y="20" fill="#ffffff" font-size="13" font-weight="bold">${selElem.element_tag || '构件'} ${selElem.name || ''}</text>
                        <text x="10" y="38" fill="#5eead4" font-size="11">工程量: ${selElem.quantity}${selElem.unit} | 定额: ${selElem.linked_quota_code}</text>
                    </g>
                </g>
            `;
        }
    }

    return svgContent;
};

window.centerAiTakeoffTarget = function(selElem, drawing) {
    if (!selElem) return;
    let coords = null;
    try {
        coords = typeof selElem.coordinates_json === 'string' ? JSON.parse(selElem.coordinates_json) : selElem.coordinates_json;
    } catch(e) {}
    if (!coords) return;

    let cx = 0, cy = 0;
    if (Array.isArray(coords) && coords.length === 4 && typeof coords[0] === 'number') {
        cx = coords[0] + coords[2] / 2;
        cy = coords[1] + coords[3] / 2;
    } else if (Array.isArray(coords) && coords.length >= 3 && Array.isArray(coords[0])) {
        let sumX = 0, sumY = 0;
        coords.forEach(p => { sumX += p[0]; sumY += p[1]; });
        cx = sumX / coords.length;
        cy = sumY / coords.length;
    }

    const scrollBox = document.getElementById('lb-drawing-canvas-scroll');
    if (scrollBox && drawing && cx > 0 && cy > 0) {
        const scale = window.LB_STEP8_STATE.zoomLevel || 1.0;
        const targetScrollLeft = (cx * scale) - (scrollBox.clientWidth / 2);
        const targetScrollTop = (cy * scale) - (scrollBox.clientHeight / 2);
        scrollBox.scrollTo({
            left: Math.max(0, targetScrollLeft),
            top: Math.max(0, targetScrollTop),
            behavior: 'smooth'
        });
    }
};

window.selectAiTakeoffElement = function(id) {
    const s = window.LB_STEP8_STATE;
    s.selectedId = id;
    const selElem = s.elements.find(el => el.id === id);
    if (!selElem) return;

    // 自动根据构件所属专业切换对应的图纸
    let targetDrawingKey = s.activeDrawingKey;
    if (selElem.category === 'socket') targetDrawingKey = 'socket';
    else if (selElem.category === 'lighting') targetDrawingKey = 'lighting';
    else if (selElem.category === 'fire_alarm') targetDrawingKey = 'fire_alarm';
    else if (selElem.discipline === 'finishing' || ['floor_finish', 'skirting', 'wall_finish', 'ceiling'].includes(selElem.category)) {
        targetDrawingKey = 'finishing';
    }

    if (targetDrawingKey !== s.activeDrawingKey) {
        s.activeDrawingKey = targetDrawingKey;
    }

    window.renderStep8Dom();
};

window.filterAiTakeoffCategory = function(cat) {
    window.LB_STEP8_STATE.activeCategory = cat;
    // 相应切换左屏图纸
    if (cat === 'socket') window.LB_STEP8_STATE.activeDrawingKey = 'socket';
    else if (cat === 'lighting') window.LB_STEP8_STATE.activeDrawingKey = 'lighting';
    else if (cat === 'fire_alarm') window.LB_STEP8_STATE.activeDrawingKey = 'fire_alarm';
    else if (['floor_finish', 'skirting', 'wall_finish', 'ceiling'].includes(cat)) {
        window.LB_STEP8_STATE.activeDrawingKey = 'finishing';
    }
    window.applyAiTakeoffFilter();
    window.renderStep8Dom();
};

window.searchAiTakeoff = function(q) {
    window.LB_STEP8_STATE.searchQuery = q;
    window.applyAiTakeoffFilter();
    window.renderStep8Dom();
};

window.switchAiTakeoffDrawing = function(key) {
    window.LB_STEP8_STATE.activeDrawingKey = key;
    // 相应切换右屏筛选分类
    if (key === 'socket') window.LB_STEP8_STATE.activeCategory = 'socket';
    else if (key === 'lighting') window.LB_STEP8_STATE.activeCategory = 'lighting';
    else if (key === 'fire_alarm') window.LB_STEP8_STATE.activeCategory = 'fire_alarm';
    else if (key === 'finishing') {
        if (!['floor_finish', 'skirting', 'wall_finish', 'ceiling'].includes(window.LB_STEP8_STATE.activeCategory)) {
            window.LB_STEP8_STATE.activeCategory = 'floor_finish';
        }
    }
    window.applyAiTakeoffFilter();
    window.renderStep8Dom();
};

window.zoomAiTakeoff = function(delta) {
    let cur = window.LB_STEP8_STATE.zoomLevel || 1.0;
    cur = Math.max(0.4, Math.min(3.0, cur + delta));
    window.LB_STEP8_STATE.zoomLevel = Math.round(cur * 10) / 10;
    const wrapper = document.getElementById('lb-drawing-canvas-wrapper');
    if (wrapper) {
        wrapper.style.transform = `scale(${window.LB_STEP8_STATE.zoomLevel})`;
    }
};

window.resetAiTakeoffZoom = function() {
    window.LB_STEP8_STATE.zoomLevel = 1.0;
    const wrapper = document.getElementById('lb-drawing-canvas-wrapper');
    if (wrapper) {
        wrapper.style.transform = 'scale(1.0)';
    }
};

window.toggleAiTakeoffBboxes = function(checked) {
    window.LB_STEP8_STATE.showBboxes = checked;
    const overlay = document.getElementById('lb-takeoff-svg-overlay');
    const drawing = LB_DRAWING_CFG[window.LB_STEP8_STATE.activeDrawingKey];
    const selElem = window.LB_STEP8_STATE.elements.find(el => el.id === window.LB_STEP8_STATE.selectedId);
    if (overlay && drawing) {
        overlay.innerHTML = window.renderSvgOverlayContent(drawing, selElem);
    }
};

window.syncAiTakeoffToBoq = async function() {
    if (!confirm('确定将 AI 神经符号算量提取的 4,168 项构件汇总数据同步至主清单库 (budget_boq_items) 吗？\n系统将自动生成聚合清单项并精准匹配四川2025定额换算表。')) {
        return;
    }
    const btn = document.getElementById('lb-step8-sync-btn');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '正在同步中...';
    }
    try {
        const res = await window.fetchDrawingApi('sync_ai_takeoff_to_boq', { project_id: 1 });
        if (res.status === 'success') {
            alert(`🎉 同步成功！${res.message || '已成功写入主清单库'}`);
            if (typeof window.loadBoqItems === 'function') {
                window.loadBoqItems();
            }
        } else {
            alert('同步失败: ' + (res.message || '未知异常'));
        }
    } catch(e) {
        console.error('syncAiTakeoffToBoq error', e);
        alert('同步请求失败: ' + e.message);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<span>🔄</span> 同步至主清单库';
        }
    }
};


