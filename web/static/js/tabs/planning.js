/* Planning Workflow Tab Logic */

async function generatePlanning() {
    const btn = document.getElementById('btnGenPlanning');
    if (!btn) return;
    const oldHtml = btn.innerHTML;
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 专家策划风暴进行中 (约需1分钟)...');
    
    try {
        const res = await api('generate_planning', {
            photo_description: document.getElementById('plan_photo_desc').value,
            distance: document.getElementById('plan_distance').value,
            nearby_industry: document.getElementById('plan_nearby').value,
            intent: document.getElementById('plan_intent').value,
            area: document.getElementById('plan_area').value,
            land_type: document.getElementById('plan_land_type').value
        });
        if (res.success) {
            window.LAST_PLANNING_DATA = res.data;
            document.getElementById('planningResults').style.display = 'block';
            document.getElementById('plan_brainstorm').innerText = res.data.brainstorm_log || '策划逻辑推演完成';
            renderPlanningCards(res.data);
            showToast('策划方案生成完成！请查看方案。');
        } else {
            showToast('策划失败: ' + (escapeHtml(res.error) || '未知错误'), 'error');
        }
    } catch (e) {
        showToast('请求出错: ' + e, 'error');
    } finally {
        btn.disabled = false;
        safeSetHTML(btn, oldHtml);
    }
}

function renderPlanningCards(data) {
    const cardBox = document.getElementById('plan_cards');
    const riskBox = document.getElementById('plan_risks');
    if (!cardBox || !data || !data.plans) return;

    if (data.risk_dashboard) {
        safeSetHTML(riskBox, Object.entries(data.risk_dashboard).map(([k, v]) => `
            <div style="background:rgba(248,113,113,0.1); border:1px solid rgba(248,113,113,0.3); padding:8px 12px; border-radius:8px; font-size:12px">
                <span style="color:var(--dim)">${escapeHtml(k)}:</span>
                <span style="color:var(--danger); font-weight:bold">${escapeHtml(v)}</span>
            </div>
        `).join(''));
    }

    safeSetHTML(cardBox, data.plans.map(p => `
        <div class="step" style="background:var(--card); border:1px solid var(--border); margin-bottom:15px">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px">
                <div style="font-size:18px; font-weight:700; color:var(--accent)">方案 ${p.plan_id}: ${escapeHtml(p.title)}</div>
                <div style="display:flex;gap:6px;flex-wrap:wrap"><button class="btn btn-primary" onclick="confirmPlan(${p.plan_id}, '${escapeHtml(p.title)}')" style="padding:6px 14px; font-size:12px; height:32px">📊 测算 ROI</button><button class="btn btn-secondary" onclick="sendPlanToPromo(${p.plan_id})" style="padding:6px 14px; font-size:12px; height:32px">🎬 转拍摄脚本</button><button class="btn btn-secondary" onclick="sendPlanToOwnerPromo(${p.plan_id})" style="padding:6px 14px; font-size:12px; height:32px">📂 转业主素材</button><button class="btn btn-secondary" onclick="sendPlanToMatrix(${p.plan_id})" style="padding:6px 14px; font-size:12px; height:32px">🔐 发布排期</button></div>
            </div>
            <div style="color:var(--dim); font-size:14px; line-height:1.6; padding:12px; background:var(--bg); border-radius:8px; border:1px dotted var(--border)">
                ${escapeHtml(p.business_model)}
            </div>
            <div style="margin-top:12px; display:grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap:10px">
                ${Object.entries(p.image_prompts || {}).map(([type, prompt]) => `
                    <div style="font-size:11px; color:var(--dim); background:var(--card2); padding:8px; border-radius:6px; border:1px solid var(--border)">
                        <div style="color:var(--accent2); margin-bottom:4px; font-weight:bold">${type}</div>
                        ${prompt}
                        <button onclick="copyText('${prompt.replace(/'/g,"\\'")}', this)" style="background:none; border:none; color:var(--accent); cursor:pointer; float:right">📋</button>
                    </div>
                `).join('')}
            </div>
        </div>
    `).join(''));
}

async function confirmPlan(planId, title) {
    document.getElementById('financialReport').style.display = 'block'
    var reportBox = document.getElementById('report_content')
    safeSetHTML(reportBox, '<div class="status info">⚡ 正在测算 ROI...</div>')
    try {
        var resp = await fetch('/api', {
            method:'POST',
            headers: {'Content-Type': 'application/json', 'X-Agri-Studio-Token': getStudioWriteToken?.() || ''},
            body:JSON.stringify({action:'calculate_investment', _token: getStudioWriteToken?.() || '', plan_id:planId, plan_title:title})
        })
        var res = await resp.json()
        if(res.success) {
            var f = res.data.financial_report
            safeSetHTML(reportBox, '<div style="font-size:32px;font-weight:900;color:var(--accent)">'+f.roi_analysis.payback_period_years+' 年回本</div><div>总投资: ¥'+f.roi_analysis.total_initial_investment.toLocaleString()+'</div><div>IRR: '+f.roi_analysis.irr+'</div>')
        } else {
            safeSetHTML(reportBox, '<div class="status error">测算失败: '+escapeHtml(res.error)+'</div>')
        }
    } catch(e) {
        safeSetHTML(reportBox, '<div class="status error">'+e+'</div>')
    }
}

async function generateResourceScript() {
    const resource = document.getElementById('resourceInput').value.trim()
    const countEl = document.getElementById('resourceCount')
    const count = countEl ? countEl.value : 3
    const btn = document.getElementById('btnGenResourceScript')
    if (!resource) { showToast('请输入资源详情', 'error'); return; }

    btn.disabled = true
    const oldHtml = btn.innerHTML
    safeSetHTML(btn, '<span class="spinner"></span> 正在为您创编 ' + count + ' 条精品口播文案...')

    try {
        const res = await api('generate_resource_script', {resource, count})
        if (res.success && res.script) {
            document.getElementById('resourceScriptResult').style.display = 'block'
            document.getElementById('resourceScriptText').value = res.script
            showToast('资源口播文案创编成功！')
        } else {
            showToast('生成失败: ' + (escapeHtml(res.error) || '未知错误'), 'error')
        }
    } catch (e) {
        showToast('网络请求出错: ' + e, 'error')
    } finally {
        btn.disabled = false
        safeSetHTML(btn, oldHtml)
    }
}


function _planningResourceText(plan) {
    return `【产业策划方案】${plan.title || ''}
【商业模式】${plan.business_model || ''}
【宣传片重点】突出区位、面积、土地性质、水电路配套、适合项目和看地CTA。`
}

function sendPlanToPromo(planId) {
    const plan = (window.LAST_PLANNING_DATA?.plans || []).find(p => Number(p.plan_id) === Number(planId))
    if (!plan) return showToast('未找到方案，请先生成产业策划', 'error')
    switchPromoMode('pre-plan')
    const box = document.getElementById('landDetails')
    if (box) box.value = _planningResourceText(plan)
    showToast('已送入现场自主拍摄模式，可直接生成宣传片策划案', 'success')
}

function sendPlanToOwnerPromo(planId) {
    const plan = (window.LAST_PLANNING_DATA?.plans || []).find(p => Number(p.plan_id) === Number(planId))
    if (!plan) return showToast('未找到方案，请先生成产业策划', 'error')
    switchPromoMode('owner-material')
    const box = document.getElementById('promo_ownerLandDetails')
    if (box) box.value = _planningResourceText(plan)
    updateOwnerCreateGate('promo')
    showToast('已送入业主素材模式，请选择素材目录后扫描合成', 'success')
}

function sendPlanToMatrix(planId) {
    const plan = (window.LAST_PLANNING_DATA?.plans || []).find(p => Number(p.plan_id) === Number(planId))
    if (plan && navigator.clipboard) navigator.clipboard.writeText(`标题：${plan.title || ''}\n文案：${plan.business_model || ''}\n#土地流转 #农业项目 #同城招商`)
    promoGoMatrixPublish()
}