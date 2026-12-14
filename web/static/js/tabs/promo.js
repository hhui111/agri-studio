/* Promo Workflow Tab Logic */

/*
 * 每个大类都包含 3 个通用二级分类 + 若干该类独有的特色分类
 * 通用分类: road(交通道路), water_src(水源排灌), support(配套用房)
 * 特色分类: 各大类独有
 */
const SECONDARY_CATS = {
    land: [
        { key: 'road',      name: '🛣️ 交通道路', desc: '道路实拍/主干道/通行条件', common: true },
        { key: 'water_src', name: '💧 水源排灌', desc: '水源/灌溉设施/排水沟渠', common: true },
        { key: 'support',   name: '🏠 配套用房', desc: '看护房/仓储房/管理用房', common: true },
        { key: 'soil',      name: '🌾 土质地貌', desc: '地块全景/土壤特写/地形地貌' },
        { key: 'power',     name: '⚡ 电力设施', desc: '变压器/三相电/电线杆/配电箱' },
        { key: 'fence',     name: '🚧 围栏管护', desc: '围栏/围墙/监控/看护设施' }
    ],
    water: [
        { key: 'road',      name: '🛣️ 交通道路', desc: '环湖路/进场道路/通行条件', common: true },
        { key: 'water_src', name: '💧 水源来源', desc: '进水渠/山泉/地下水/降水', common: true },
        { key: 'support',   name: '🏠 配套用房', desc: '管理房/仓储房/看护房', common: true },
        { key: 'waterbody', name: '🐟 水体水域', desc: '水库/鱼塘/河流/湖泊/面积展示' },
        { key: 'equipment', name: '⚙️ 增氧投喂', desc: '增氧泵/投喂机/抬网/渔业设备' }
    ],
    farmhouse: [
        { key: 'road',      name: '🛣️ 交通道路', desc: '进村道路/周边公路/停车条件', common: true },
        { key: 'water_src', name: '💧 水源排灌', desc: '自来水/泉水/水井/用水条件', common: true },
        { key: 'support',   name: '🏠 配套用房', desc: '附属房/杂物间/车库/储藏间', common: true },
        { key: 'structure', name: '🧱 房屋结构', desc: '外观/层数/框架结构/朝向/年代' },
        { key: 'courtyard', name: '🏡 院落土地', desc: '小院面积/院坝/可种土地/鱼塘' },
        { key: 'interior',  name: '🛋️ 室内配置', desc: '精装修/家具家电/户型布局' },
        { key: 'scenery',   name: '🌲 周边环境', desc: '视野景观/绿化/周边设施/学校医院' }
    ],
    farm: [
        { key: 'road',      name: '🛣️ 交通道路', desc: '大车通行/进场道路/物流通道', common: true },
        { key: 'water_src', name: '💧 水源排灌', desc: '水源保障/蓄水池/灌溉系统', common: true },
        { key: 'support',   name: '🏠 配套用房', desc: '管理房/民宿/餐厅/办公用房', common: true },
        { key: 'layout',    name: '🗺️ 规划业态', desc: '农场规划图/种植区/养殖区/建筑区' },
        { key: 'leisure',   name: '🎯 休闲配套', desc: '餐饮/住宿/游乐/露营/体验活动' },
        { key: 'nature',    name: '🌳 生态风光', desc: '山水景观/生态植被/自然风光' }
    ],
    facility: [
        { key: 'road',       name: '🛣️ 交通道路', desc: '进场硬化道路/货车通行/装卸区', common: true },
        { key: 'water_src',  name: '💧 水源排灌', desc: '水源保障/排水系统/消防用水', common: true },
        { key: 'support',    name: '🏠 配套用房', desc: '宿舍/办公楼/管理用房', common: true },
        { key: 'greenhouse', name: '☀️ 温室大棚', desc: '钢架大棚/连栋温室/跨度/覆盖材料' },
        { key: 'coldstorage',name: '❄️ 冷库设施', desc: '气调冷库/容量/制冷机组/温度范围' },
        { key: 'shed',       name: '🐄 养殖圈舍', desc: '标准化鸡舍/猪舍/自动化清粪/饲喂' },
        { key: 'power',      name: '⚡ 电力设施', desc: '三相电/变压器/配电设施' }
    ],
    demand: [
        { key: 'location',   name: '📍 意向区域', desc: '需求区位/意向区位/区域要求' },
        { key: 'area',       name: '📐 面积要求', desc: '需求面积/规模要求/亩数要求' },
        { key: 'budget',     name: '💰 意向资金', desc: '预算资金/资金实力/价格要求' },
        { key: 'intent',     name: '💡 用途意向', desc: '用途意向/意向项目/拟建业态' },
        { key: 'support_req',name: '🏠 配套要求', desc: '交通道路/水源排灌/配套用房/电力等配套设施要求' }
    ]
};

let CURRENT_CLASSIFIED_POOLS = {};
let OWNER_MEDIA_SCAN_READY = false;
let OWNER_MEDIA_SCAN_SUMMARY = null;
let OWNER_LAST_SCAN_SIGNATURE = '';

function getPromoSharedEl(idSuffix) {
    return document.getElementById(`promo_${idSuffix}`) || document.getElementById(idSuffix);
}

function setStatusText(el, message, color) {
    if (!el) return;
    if (color) el.style.color = color;
    el.textContent = message || '';
}

function promoMediaUrl(itemOrPath) {
    if (!itemOrPath) return '';
    if (typeof itemOrPath === 'object') return itemOrPath.media_url || itemOrPath.url || (itemOrPath.media_id ? `/media/${itemOrPath.media_id}` : '');
    return '';
}

function setMediaPreview(videoEl, itemOrPath) {
    if (!videoEl) return;
    videoEl.src = promoMediaUrl(itemOrPath);
}

function createPreviewElement(item, height = '140px') {
    const isVideo = item.type === 'video' || String(item.path || '').toLowerCase().match(/\.(mp4|mov|avi|mkv|webm)$/);
    const el = document.createElement(isVideo ? 'video' : 'img');
    el.src = promoMediaUrl(item);
    el.style = `width:100%;height:${height};object-fit:cover;border-radius:8px;background:#000`;
    if (isVideo) {
        el.controls = true;
        el.preload = 'metadata';
    }
    return el;
}

function renderPanel(panelId, title, rows) {
    const panel = document.getElementById(panelId);
    if (!panel) return;
    panel.innerHTML = '';
    if (!rows || !rows.length) {
        panel.style.display = 'none';
        return;
    }
    panel.style.display = 'block';
    const label = document.createElement('div');
    label.className = 'label';
    label.textContent = title;
    panel.appendChild(label);
    rows.forEach(row => {
        const div = document.createElement('div');
        div.style = 'font-size:12px;line-height:1.5;color:var(--dim);margin-top:4px';
        div.textContent = row;
        panel.appendChild(div);
    });
}

function renderPromoResultPanels(res) {
    const coverage = (res.coverage || []).map(x => `${x.status === 'covered' ? '✅' : x.status === 'risk' ? '⚠️' : '❌'} ${x.name}: ${x.suggestion || x.status || ''}`);
    const audit = res.content_audit || {};
    const compliance = [];
    (audit.must_fix || []).forEach(x => compliance.push(`🚫 ${x}`));
    (audit.suggestions || []).forEach(x => compliance.push(`⚠️ ${x}`));
    if (audit.publish_disclaimer) compliance.push(`声明：${audit.publish_disclaimer}`);
    const quality = ((res.quality_check || {}).checks || []).map(x => `${x.ok ? '✅' : '❌'} ${x.name}${x.value !== undefined ? `：${x.value}` : ''}`);
    if ((res.quality_check || {}).status) quality.unshift(`状态：${res.quality_check.status}`);
    renderPanel('promoCoveragePanel', '📸 素材覆盖度', coverage);
    renderPanel('promoCompliancePanel', '🛡️ 合规质检', compliance);
    renderPanel('promoQualityPanel', '🎞️ 成品质检', quality);
    renderPromoOpsBoard(res);
}

function renderPromoOpsBoard(res = {}) {
    const box = document.getElementById('promoOpsCards');
    if (!box) return;
    const stages = [
        ['资源信息', document.getElementById('landDetails')?.value.trim() || getOwnerEl('promo', 'ownerLandDetails')?.value.trim() ? '已填写' : '待填写'],
        ['策划案', (window.CURRENT_PROMO_PLAN || res.plan) ? '已生成' : '待生成'],
        ['素材扫描', OWNER_MEDIA_SCAN_READY || res.coverage ? '已扫描' : '待扫描'],
        ['分镜匹配', res.plan || window.CURRENT_PROMO_PLAN ? '可匹配' : '待策划'],
        ['合成', res.video_path || (res.results || []).some(r => r.success) ? '已出片' : '待合成'],
        ['质检', res.quality_check ? (res.quality_check.status || '已检查') : '待质检'],
        ['矩阵发布', '待创建任务'],
    ];
    safeSetHTML(box, stages.map(([name, status]) => `<div class="owner-stat-chip ${status.includes('已') || status.includes('可') ? 'has-media' : 'empty'}"><b>${escapeHtml(name)}</b><br>${escapeHtml(status)}</div>`).join(''));
}

function promoGoMatrixPublish() {
    if (typeof goMatrixSub === 'function') {
        goMatrixSub('ai-fast-mix');
        showToast('已进入 ④ 成片发布，请选择刚生成的宣传片成品创建发布任务。', 'success');
    } else if (typeof switchTab === 'function') {
        switchTab('ai-fast-mix');
        showToast('已进入 ④ 成片发布，请选择刚生成的宣传片成品创建发布任务。', 'success');
    } else {
        window.location.hash = '#ai-fast-mix';
    }
}

function initPromoTab() {
    if (typeof renderPromoOpsBoard === 'function') renderPromoOpsBoard();
    if (typeof switchPromoMode === 'function') switchPromoMode('pre-plan');
}
window.initPromoTab = initPromoTab;



function getActiveOwnerPrefix(prefix) {
    if (prefix === 'promo' || prefix === 'fastmix') return prefix;
    const promoWorkflow = document.getElementById('promo-workflow');
    if (promoWorkflow && promoWorkflow.classList.contains('active')) {
        return 'promo';
    }
    return 'fastmix';
}

function getOwnerEl(prefix, idSuffix) {
    prefix = getActiveOwnerPrefix(prefix);
    return document.getElementById(`${prefix}_${idSuffix}`) || document.getElementById(idSuffix);
}

function getOwnerScanSignature(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const majorCategory = getOwnerEl(prefix, 'ownerPromoMajorCategory')?.value || '';
    const mediaDir = getOwnerEl(prefix, 'ownerPromoMediaDir')?.value.trim() || '';
    const batchCategorized = getOwnerEl(prefix, 'ownerBatchCategorized')?.checked ? 'batch' : 'single';
    return `${majorCategory}|${mediaDir}|${batchCategorized}`;
}

function getOwnerPoolStats(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const majorCat = getOwnerEl(prefix, 'ownerPromoMajorCategory')?.value || 'land';
    const subCats = SECONDARY_CATS[majorCat] || [];
    const stats = subCats.map(sc => ({
        key: sc.key,
        name: sc.name,
        count: (CURRENT_CLASSIFIED_POOLS[sc.key] || []).length
    }));
    const total = stats.reduce((sum, item) => sum + item.count, 0);
    const filled = stats.filter(item => item.count > 0).length;
    return { stats, total, filled };
}

function setOwnerProgress(stage, prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const order = ['Info', 'Scan', 'Review', 'Create'];
    const activeIndex = order.indexOf(stage);
    order.forEach((name, index) => {
        const el = document.getElementById(`ownerProgress${name}`);
        if (!el) return;
        el.classList.toggle('active', index === activeIndex);
        el.classList.toggle('done', activeIndex > index);
    });
}

function setOwnerMediaDirFeedback(message, type = '', prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const feedback = getOwnerEl(prefix, 'ownerMediaDirFeedback');
    const input = getOwnerEl(prefix, 'ownerPromoMediaDir');
    if (!feedback || !input) return;
    feedback.textContent = message || '';
    feedback.className = `owner-inline-feedback ${type}`;
    input.classList.toggle('input-error', type === 'error');
    input.classList.toggle('input-success', type === 'success');
}

function invalidateOwnerScan(reason = '', prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    OWNER_MEDIA_SCAN_READY = false;
    OWNER_MEDIA_SCAN_SUMMARY = null;
    OWNER_LAST_SCAN_SIGNATURE = '';
    CURRENT_CLASSIFIED_POOLS = {};
    const summary = getOwnerEl(prefix, 'ownerScanSummary');
    const review = getOwnerEl(prefix, 'ownerCreateReview');
    const visual = getOwnerEl(prefix, 'ownerMediaVisualModule');
    if (summary) summary.style.display = 'none';
    if (review) review.style.display = 'none';
    if (visual) visual.style.display = 'none';
    if (reason) setOwnerMediaDirFeedback(reason, 'warn', prefix);
    updateOwnerCreateGate(prefix);
    setOwnerProgress('Info', prefix);
}

function updateOwnerCreateGate(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const btn = getOwnerEl(prefix, 'btnCreateOwnerPromo');
    const mixBtn = getOwnerEl(prefix, 'btnOwnerSmartMix');
    if (!btn && !mixBtn) return;
    const details = getOwnerEl(prefix, 'ownerLandDetails')?.value.trim() || '';
    const mediaDir = getOwnerEl(prefix, 'ownerPromoMediaDir')?.value.trim() || '';
    const signatureMatches = OWNER_LAST_SCAN_SIGNATURE && OWNER_LAST_SCAN_SIGNATURE === getOwnerScanSignature(prefix);
    const ready = Boolean(details && mediaDir && OWNER_MEDIA_SCAN_READY && signatureMatches);
    const setButton = (el, readyText, btnPrefix) => {
        if (!el) return;
        el.disabled = !ready;
        el.textContent = ready ? readyText : `${btnPrefix} 请先扫描分类素材`;
        if (!details) el.textContent = `${btnPrefix} 请先填写资源信息`;
        else if (!mediaDir) el.textContent = `${btnPrefix} 请先选择素材目录`;
        else if (!signatureMatches && OWNER_MEDIA_SCAN_READY) el.textContent = `${btnPrefix} 素材配置已变化，请重新扫描`;
    };
    setButton(btn, '🚀 开始一键合成', '🚀');
    setButton(mixBtn, '🎛 智能混剪生成', '🎛');
}

function renderOwnerScanSummary(message = '', prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const summary = getOwnerEl(prefix, 'ownerScanSummary');
    if (!summary) return;
    const { stats, total, filled } = getOwnerPoolStats(prefix);
    const chips = stats.map(item => {
        const cls = item.count > 0 ? 'owner-stat-chip has-media' : 'owner-stat-chip empty';
        return `<span class="${cls}">${escapeHtml(item.name)} ${item.count} 条</span>`;
    }).join('');
    summary.style.display = 'block';
    safeSetHTML(summary, `
        <div style="font-weight:700;color:var(--accent);margin-bottom:8px">✅ 素材分类结果预览</div>
        <div style="color:var(--dim);font-size:13px;margin-bottom:10px">${escapeHtml(message || `已识别 ${total} 条素材，覆盖 ${filled}/${stats.length} 个分类。可在下方手动调整分类后再合成。`)}</div>
        <div class="owner-stat-grid">${chips}</div>
    `);
}

function renderOwnerCreateReview(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const review = getOwnerEl(prefix, 'ownerCreateReview');
    if (!review) return;
    const majorSelect = getOwnerEl(prefix, 'ownerPromoMajorCategory');
    const styleSelect = getOwnerEl(prefix, 'ownerPromoStyle');
    const mediaDir = getOwnerEl(prefix, 'ownerPromoMediaDir')?.value.trim() || '';
    const batchCategorized = getOwnerEl(prefix, 'ownerBatchCategorized')?.checked;
    const { total, filled, stats } = getOwnerPoolStats(prefix);
    const activeCats = stats.filter(item => item.count > 0).map(item => `${item.name.replace(/^\S+\s*/, '')} ${item.count}`).join(' / ') || '暂无';
    review.style.display = 'block';
    safeSetHTML(review, `
        <div style="font-weight:700;color:var(--accent);margin-bottom:8px">📋 合成前确认</div>
        <div class="owner-review-grid">
            <div><b>资源类型</b><span>${escapeHtml(majorSelect?.selectedOptions?.[0]?.textContent || '')}</span></div>
            <div><b>视觉风格</b><span>${escapeHtml(styleSelect?.selectedOptions?.[0]?.textContent || '')}</span></div>
            <div><b>素材目录</b><span title="${escapeHtml(mediaDir)}">${escapeHtml(mediaDir.split('/').pop() || mediaDir)}</span></div>
            <div><b>合成方式</b><span>${batchCategorized ? '智能组合生成多版本' : '单条宣传片'}</span></div>
            <div><b>素材覆盖</b><span>${total} 条素材 / ${filled} 个分类</span></div>
            <div><b>分类明细</b><span>${escapeHtml(activeCats)}</span></div>
        </div>
    `);
}

async function selectPromoFolder() {
    const res = await api('select_folder_ui');
    if (res.success && res.path) {
        document.getElementById('promoMediaDir').value = res.path;
        showToast('已选择文件夹: ' + res.path.split('/').pop(), 'success');
        // 自动触发一次扫描，让用户体验更丝滑
        scanMediaDir();
    } else if (res.error && res.error !== 'canceled') {
        showToast(res.error, 'error');
    }
}

async function scanMediaDir() {
    const mediaDir = document.getElementById('promoMediaDir').value.trim();
    if (!mediaDir) { showToast('请输入素材目录', 'error'); return; }
    const res = await api('scan_media_ui', {media_dir: mediaDir});
    if (res.success) {
        document.getElementById('mediaVisualModule').style.display = 'block';
        const gallery = document.getElementById('mediaGallery');
        gallery.innerHTML = '';
        res.files.forEach(f => {
            const div = document.createElement('div');
            div.className = 'img-item';
            div.appendChild(createPreviewElement(f, '120px'));
            gallery.appendChild(div);
        });
        
        if (typeof CURRENT_PROMO_PLAN === 'undefined' || !CURRENT_PROMO_PLAN) {
            const sessionRes = await api('get_session');
            if (sessionRes.success && sessionRes.job && sessionRes.job.promo_plan) {
                CURRENT_PROMO_PLAN = sessionRes.job.promo_plan;
            } else {
                CURRENT_PROMO_PLAN = {
                    script: [
                        {scene_num: 1, visual: "地块远景航拍，体现整体轮廓与地理区位优势。", audio: "这片土地拥有优越的地理区位，发展潜力巨大。"},
                        {scene_num: 2, visual: "主干道及通达性实拍，突出交通运输便捷性。", audio: "便利的交通网络，让物资运送更加快捷高效。"},
                        {scene_num: 3, visual: "地貌特写与土壤墒情展示，凸显优越的土地物理特征。", audio: "肥沃的土壤与优质的水源，是现代农业的基石。"},
                        {scene_num: 4, visual: "周边产业配套或协作厂区鸟瞰，体现商业合力。", audio: "完善的周边产业配套，为您的项目保驾护航。"}
                    ]
                };
            }
        }
        renderStoryboard(res.files);
    } else {
        showToast(res.error || '扫描素材目录失败', 'error');
    }
}

async function doPlanShooting() {
  const details = document.getElementById('landDetails').value.trim();
  const style = document.getElementById('promoStyle').value;
  if (!details) { showToast('请输入土地情况', 'error'); return; }
  const res = await api('plan_shooting_ui', {details, style});
  if (res.success) {
    document.getElementById('planContent').textContent = res.plan_text;
    document.getElementById('planResult').style.display = 'block';
    if (res.plan) CURRENT_PROMO_PLAN = res.plan;
    document.getElementById('p2').classList.remove('locked');
    document.getElementById('p2').classList.add('active');
  }
}

async function doCreatePromo() {
    const mediaDir = document.getElementById('promoMediaDir').value.trim();
    if (!mediaDir) { showToast('请输入素材目录', 'error'); return; }
    
    const btn = document.getElementById('btnCreatePromo');
    const statusDiv = getPromoSharedEl('promoRenderStatus');
    const resultDiv = getPromoSharedEl('promoVideoResult');
    
    btn.disabled = true;
    btn.textContent = '🎬 正在合成中，请稍候...';
    statusDiv.style.color = 'var(--accent2)';
    setStatusText(statusDiv, '⏳ 正在读取素材、合成语音并调用 FFmpeg 渲染视频，可能需要数十秒，请勿刷新页面...', 'var(--accent2)');
    resultDiv.style.display = 'none';

    try {
        const res = await api('create_promo_ui', {media_dir: mediaDir});
        if (res.success) {
            setStatusText(statusDiv, '✅ ' + (res.message || '宣传片合成成功！'), '#10B981');
            setMediaPreview(getPromoSharedEl('promoVideoPlayer'), res.media_id ? res : res.video_path);
            renderPromoResultPanels(res);
            resultDiv.style.display = 'block';
            showToast('宣传片合成成功！', 'success');
        } else {
            setStatusText(statusDiv, '❌ 合成失败: ' + (res.error || '未知错误'), '#EF4444');
            showToast(res.error, 'error');
        }
    } catch (err) {
        setStatusText(statusDiv, '❌ 网络请求异常，请重试。', '#EF4444');
        showToast('合成异常', 'error');
    } finally {
        btn.disabled = false;
        btn.textContent = '开始合片';
    }
}

function renderStoryboard(files) { 
    var board = document.getElementById('storyboard'); 
    if(!board||!CURRENT_PROMO_PLAN) return; 
    board.innerHTML = ''; 
    CURRENT_PROMO_PLAN.script.forEach((scene,i)=>{ 
        var div = document.createElement('div'); 
        div.style='background:var(--card2);padding:12px;border:1px solid var(--border);border-radius:12px;font-size:12px;display:flex;flex-direction:column;gap:8px'; 
        var f = files[i%files.length]; 
        
        var mediaHtml = '';
        if (f) {
            if (f.type === 'video') {
                mediaHtml = `<video src="${escapeHtml(promoMediaUrl(f))}" style="width:100%;height:140px;object-fit:cover;border-radius:8px;background:#000" controls preload="metadata"></video>`;
            } else {
                mediaHtml = `<img alt="媒体素材预览" src="${escapeHtml(promoMediaUrl(f))}" style="width:100%;height:140px;object-fit:cover;border-radius:8px;background:#000">`;
            }
        }
        
        var visual = scene.visual || scene.content || '';
        var audio = scene.audio || '';
        
        safeSetHTML(div, `
            ${mediaHtml}
            <div style="font-weight:bold;color:var(--accent);font-size:13px">第 ${(scene.scene_num||i+1)} 幕</div>
            <div style="color:var(--text);line-height:1.4">🎬 <b>画面：</b>${escapeHtml(visual)}</div>
            ${audio ? `<div style="color:var(--accent2);line-height:1.4">🎙️ <b>旁白：</b>${escapeHtml(audio)}</div>` : ''}
        `);
        board.appendChild(div); 
    }); 
}

function switchPromoMode(mode) {
    const prePlanWorkflow = document.getElementById('prePlanWorkflow');
    const ownerMaterialWorkflow = document.getElementById('ownerMaterialWorkflow');
    const batchTemplateWorkflow = document.getElementById('batchTemplateWorkflow');
    const promoPlanningWorkflow = document.getElementById('promoPlanningWorkflow');
    
    const btnSwitchPrePlan = document.getElementById('btnSwitchPrePlan');
    const btnSwitchOwner = document.getElementById('btnSwitchOwner');
    const btnSwitchBatch = document.getElementById('btnSwitchBatch');
    const btnSwitchPlanning = document.getElementById('btnSwitchPlanning');
    
    setStatusText(getPromoSharedEl('promoRenderStatus'), '');
    document.getElementById('promo_promoVideoResult').style.display = 'none';
    document.getElementById('promo_promoVideoPlayer').src = '';
    
    if (mode === 'pre-plan') {
        prePlanWorkflow.style.display = 'block';
        ownerMaterialWorkflow.style.display = 'none';
        if (batchTemplateWorkflow) batchTemplateWorkflow.style.display = 'none';
        if (promoPlanningWorkflow) promoPlanningWorkflow.style.display = 'none';
        
        btnSwitchPrePlan.className = 'btn btn-primary';
        btnSwitchOwner.className = 'btn btn-secondary';
        if (btnSwitchBatch) btnSwitchBatch.className = 'btn btn-secondary';
        if (btnSwitchPlanning) btnSwitchPlanning.className = 'btn btn-secondary';
    } else if (mode === 'owner-material') {
        prePlanWorkflow.style.display = 'none';
        ownerMaterialWorkflow.style.display = 'block';
        if (batchTemplateWorkflow) batchTemplateWorkflow.style.display = 'none';
        if (promoPlanningWorkflow) promoPlanningWorkflow.style.display = 'none';
        
        btnSwitchPrePlan.className = 'btn btn-secondary';
        btnSwitchOwner.className = 'btn btn-primary';
        if (btnSwitchBatch) btnSwitchBatch.className = 'btn btn-secondary';
        if (btnSwitchPlanning) btnSwitchPlanning.className = 'btn btn-secondary';
        
        scanOwnerMediaDir('promo');
        if (!getOwnerEl('promo', 'ownerLandDetails')?.value.trim()) {
            onOwnerMajorCategoryChange('promo', true);
        }
        bindOwnerPromoEvents();
        updateOwnerCreateGate('promo');
        setOwnerProgress(OWNER_MEDIA_SCAN_READY ? 'Review' : 'Info', 'promo');
    } else if (mode === 'industry-planning') {
        prePlanWorkflow.style.display = 'none';
        ownerMaterialWorkflow.style.display = 'none';
        if (batchTemplateWorkflow) batchTemplateWorkflow.style.display = 'none';
        if (promoPlanningWorkflow) promoPlanningWorkflow.style.display = 'block';

        btnSwitchPrePlan.className = 'btn btn-secondary';
        btnSwitchOwner.className = 'btn btn-secondary';
        if (btnSwitchBatch) btnSwitchBatch.className = 'btn btn-secondary';
        if (btnSwitchPlanning) btnSwitchPlanning.className = 'btn btn-primary';
    } else {
        // batch-template
        prePlanWorkflow.style.display = 'none';
        ownerMaterialWorkflow.style.display = 'none';
        if (promoPlanningWorkflow) promoPlanningWorkflow.style.display = 'none';
        if (batchTemplateWorkflow) batchTemplateWorkflow.style.display = 'block';
        
        btnSwitchPrePlan.className = 'btn btn-secondary';
        btnSwitchOwner.className = 'btn btn-secondary';
        if (btnSwitchBatch) btnSwitchBatch.className = 'btn btn-primary';
        if (btnSwitchPlanning) btnSwitchPlanning.className = 'btn btn-secondary';
        
        // 自动初始化一下模板
        if (typeof applyBatchTemplate === 'function') applyBatchTemplate();
    }
}

async function selectOwnerPromoFolder(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const res = await api('select_folder_ui');
    if (res.success && res.path) {
        getOwnerEl(prefix, 'ownerPromoMediaDir').value = res.path;
        showToast('已选择文件夹: ' + res.path.split('/').pop(), 'success');
        invalidateOwnerScan('已选择新目录，请扫描分类素材', prefix);
        scanOwnerMediaDir(prefix);
    } else if (res.error && res.error !== 'canceled') {
        showToast(res.error, 'error');
    }
}

async function selectOwnerSmartMixBgmFolder(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const res = await api('select_folder_ui');
    if (res.success && res.path) {
        getOwnerEl(prefix, 'ownerSmartMixBgmDir').value = res.path;
        showToast('已选择背景音乐目录: ' + res.path.split('/').pop(), 'success');
    } else if (res.error && res.error !== 'canceled') {
        showToast(res.error, 'error');
    }
}

async function scanOwnerMediaDir(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const mediaDir = getOwnerEl(prefix, 'ownerPromoMediaDir').value.trim();
    if (!mediaDir) return;
    updateOwnerCreateGate(prefix);
    
    // 如果勾选了智能分类组合，我们不再渲染全量素材，用户必须点击“扫描分类”
    const batchCategorized = getOwnerEl(prefix, 'ownerBatchCategorized')?.checked;
    if (batchCategorized) {
        getOwnerEl(prefix, 'ownerMediaVisualModule').style.display = 'none';
        return;
    }
    
    const res = await api('scan_media_ui', {media_dir: mediaDir});
    if (res.success) {
        getOwnerEl(prefix, 'ownerMediaVisualModule').style.display = 'block';
        getOwnerEl(prefix, 'ownerMediaGallery').style.display = 'grid';
        
        const clGroups = getOwnerEl(prefix, 'ownerClassifiedGroups');
        if (clGroups) clGroups.style.display = 'none';
        
        const sbLabel = getOwnerEl(prefix, 'ownerStoryboardLabel');
        if (sbLabel) sbLabel.style.display = 'block';
        
        const gallery = getOwnerEl(prefix, 'ownerMediaGallery');
        gallery.innerHTML = '';
        res.files.forEach(f => {
            const div = document.createElement('div');
            div.className = 'img-item';
            div.appendChild(createPreviewElement(f, '120px'));
            gallery.appendChild(div);
        });
        
        safeSetHTML(getOwnerEl(prefix, 'ownerStoryboard'), '<div style="color:var(--dim);grid-column:1/-1;text-align:center;padding:20px;font-size:13px">⏳ 一键合成时，AI 将自动分析素材并生成对齐每一幕的故事板</div>');
        OWNER_MEDIA_SCAN_READY = true;
        OWNER_LAST_SCAN_SIGNATURE = getOwnerScanSignature(prefix);
        updateOwnerCreateGate(prefix);
    } else {
        setOwnerMediaDirFeedback(res.error || '素材目录不可用', 'error', prefix);
    }
}

async function doClassifyOwnerMedia(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const majorCategory = getOwnerEl(prefix, 'ownerPromoMajorCategory').value;
    const mediaDir = getOwnerEl(prefix, 'ownerPromoMediaDir').value.trim();
    if (!mediaDir) {
        setOwnerMediaDirFeedback('请先选择或输入素材目录', 'error', prefix);
        showToast('请先选择或输入素材目录', 'error');
        updateOwnerCreateGate(prefix);
        return;
    }
    
    const btn = getOwnerEl(prefix, 'btnClassifyOwnerMedia');
    const oldText = btn.textContent;
    btn.disabled = true;
    btn.textContent = '⏳ 正在进行 VLM 分类识别...';
    setOwnerProgress('Scan', prefix);
    setOwnerMediaDirFeedback('正在读取目录并识别素材，请稍候...', 'info', prefix);
    
    try {
        const res = await api('classify_owner_media_ui', {
            media_dir: mediaDir,
            major_category: majorCategory
        });
        if (res.success) {
            getOwnerEl(prefix, 'ownerMediaVisualModule').style.display = 'block';
            getOwnerEl(prefix, 'ownerMediaGallery').style.display = 'none';
            getOwnerEl(prefix, 'ownerClassifiedGroups').style.display = 'flex';
            
            const sbLabel = getOwnerEl(prefix, 'ownerStoryboardLabel');
            if (sbLabel) sbLabel.style.display = 'none';
            getOwnerEl(prefix, 'ownerStoryboard').innerHTML = '';
            
            // 保存至全局内存 (动态清空并加载对应大类的二级分类)
            CURRENT_CLASSIFIED_POOLS = {};
            const subCats = SECONDARY_CATS[majorCategory] || [];
            subCats.forEach(sc => {
                CURRENT_CLASSIFIED_POOLS[sc.key] = res.pools?.[sc.key] || [];
            });
            
            renderClassifiedGalleries(prefix);
            OWNER_MEDIA_SCAN_READY = true;
            OWNER_LAST_SCAN_SIGNATURE = getOwnerScanSignature(prefix);
            OWNER_MEDIA_SCAN_SUMMARY = getOwnerPoolStats(prefix);
            const total = OWNER_MEDIA_SCAN_SUMMARY.total;
            setOwnerMediaDirFeedback(`目录可用，已识别 ${total} 条素材`, 'success', prefix);
            renderOwnerScanSummary('', prefix);
            renderOwnerCreateReview(prefix);
            updateOwnerCreateGate(prefix);
            setOwnerProgress('Review', prefix);
            showToast('素材扫描及 VLM 智能分类已完成！', 'success');
        } else {
            invalidateOwnerScan(null, prefix);
            setOwnerMediaDirFeedback('分类失败: ' + (res.error || '未知错误') + '。请重新选择文件夹后再扫描。', 'error', prefix);
            renderOwnerScanError(res.error || '未知错误', prefix);
            setOwnerProgress('Scan', prefix);
            showToast('分类失败: ' + res.error, 'error');
        }
    } catch (e) {
        invalidateOwnerScan(null, prefix);
        setOwnerMediaDirFeedback('分类请求异常，请检查后端服务或目录权限。', 'error', prefix);
        renderOwnerScanError('分类请求异常，请检查后端服务或目录权限。', prefix);
        setOwnerProgress('Scan');
        showToast('分类请求异常', 'error');
        console.error(e);
    } finally {
        btn.disabled = false;
        btn.textContent = oldText;
        updateOwnerCreateGate();
    }
}

function renderOwnerScanError(message, prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const summary = getOwnerEl(prefix, 'ownerScanSummary');
    if (!summary) return;
    summary.style.display = 'block';
    safeSetHTML(summary, `
        <div style="font-weight:700;color:#EF4444;margin-bottom:8px">❌ 素材扫描失败</div>
        <div style="color:var(--dim);font-size:13px">${escapeHtml(message || '请检查素材目录是否存在，或点击“选择文件夹”重新选择。')}</div>
    `);
}

function renderClassifiedGalleries(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const majorCat = getOwnerEl(prefix, 'ownerPromoMajorCategory').value;
    const container = getOwnerEl(prefix, 'ownerClassifiedGroups');
    if (!container) return;
    
    container.innerHTML = '';
    const subCats = SECONDARY_CATS[majorCat] || [];
    
    subCats.forEach(sc => {
        // 创建分组元素
        const groupDiv = document.createElement('div');
        groupDiv.id = `group-${sc.key}`;
        groupDiv.style.display = 'none';
        
        const labelDiv = document.createElement('div');
        labelDiv.className = 'label';
        const badgeColor = sc.common ? 'rgba(59,130,246,0.8)' : 'rgba(34,197,94,0.8)';
        const badgeText = sc.common ? '通用' : '特色';
        labelDiv.style = "color:var(--accent2); font-size:12px; margin-bottom:6px";
        safeSetHTML(labelDiv, `<span style="display:inline-block;padding:1px 6px;border-radius:4px;background:${badgeColor};color:#fff;font-size:10px;margin-right:6px;vertical-align:middle">${badgeText}</span>${sc.name}池 (${sc.desc})`);
        groupDiv.appendChild(labelDiv);
        
        const galleryDiv = document.createElement('div');
        galleryDiv.className = 'img-grid';
        galleryDiv.id = `gallery-${sc.key}`;
        galleryDiv.style = "margin-bottom:10px";
        groupDiv.appendChild(galleryDiv);
        
        container.appendChild(groupDiv);
        
        const list = CURRENT_CLASSIFIED_POOLS[sc.key] || [];
        if (list.length > 0) {
            groupDiv.style.display = 'block';
            list.forEach(item => {
                const div = document.createElement('div');
                div.className = 'img-item';
                div.style = "position:relative; display:flex; flex-direction:column; gap:4px; padding-bottom:32px";
                
                div.appendChild(createPreviewElement(item, '120px'));
                
                const labelInfo = document.createElement('div');
                labelInfo.style = "background:rgba(0,0,0,0.6); color:#fff; font-size:10px; padding:4px; text-overflow:ellipsis; overflow:hidden; white-space:nowrap; border-radius:4px";
                const tagStr = item.category_label ? ` [${item.category_label}]` : '';
                labelInfo.textContent = (item.desc || '已识别') + tagStr;
                labelInfo.title = (item.desc || '') + tagStr;
                div.appendChild(labelInfo);
                
                // 下拉分类选择器
                const select = document.createElement('select');
                select.style = "width:100%; font-size:11px; padding:4px; border-radius:4px; border:1px solid var(--border); background:var(--card2); color:var(--text); outline:none; cursor:pointer";
                
                subCats.forEach(opt => {
                    const o = document.createElement('option');
                    o.value = opt.key;
                    o.textContent = opt.name;
                    if (opt.key === sc.key) o.selected = true;
                    select.appendChild(o);
                });
                // 排除选项
                const oEx = document.createElement('option');
                oEx.value = 'exclude';
                oEx.textContent = '❌ 排除此素材';
                select.appendChild(oEx);
                
                select.onchange = () => {
                    moveMediaCategory(item.path, sc.key, select.value, prefix);
                };
                
                div.appendChild(select);
                galleryDiv.appendChild(div);
            });
        }
    });
}

function moveMediaCategory(filePath, oldCat, newCat, prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const index = CURRENT_CLASSIFIED_POOLS[oldCat]?.findIndex(i => i.path === filePath);
    if (index > -1) {
        const [item] = CURRENT_CLASSIFIED_POOLS[oldCat].splice(index, 1);
        if (newCat !== 'exclude' && item) {
            item.category = newCat; // 更新分类标记
            if (!CURRENT_CLASSIFIED_POOLS[newCat]) CURRENT_CLASSIFIED_POOLS[newCat] = [];
            CURRENT_CLASSIFIED_POOLS[newCat].push(item);
            
            const majorCat = getOwnerEl(prefix, 'ownerPromoMajorCategory').value;
            const subCats = SECONDARY_CATS[majorCat] || [];
            const newCatName = subCats.find(sc => sc.key === newCat)?.name || newCat;
            showToast(`已移动 to ${newCatName} 分组`, 'info');
        } else {
            showToast('已排除此素材', 'warn');
        }
        renderClassifiedGalleries(prefix);
        renderOwnerScanSummary('分类已更新，请确认素材覆盖情况后再合成。', prefix);
        renderOwnerCreateReview(prefix);
        updateOwnerCreateGate(prefix);
    }
}

function bindOwnerPromoEvents() {
    ['promo', 'fastmix'].forEach(prefix => {
        const mediaDir = getOwnerEl(prefix, 'ownerPromoMediaDir');
        const details = getOwnerEl(prefix, 'ownerLandDetails');
        const batch = getOwnerEl(prefix, 'ownerBatchCategorized');
        const style = getOwnerEl(prefix, 'ownerPromoStyle');

        if (mediaDir && mediaDir.dataset.bound !== '1') {
            mediaDir.dataset.bound = '1';
            mediaDir.addEventListener('input', () => {
                invalidateOwnerScan('素材目录已修改，请重新扫描分类', prefix);
            });
        }
        if (details && details.dataset.bound !== '1') {
            details.dataset.bound = '1';
            details.addEventListener('input', () => {
                updateOwnerCreateGate(prefix);
            });
        }
        if (batch && batch.dataset.bound !== '1') {
            batch.dataset.bound = '1';
            batch.addEventListener('change', () => {
                invalidateOwnerScan('合成方式已变化，请重新扫描分类', prefix);
            });
        }
        if (style && style.dataset.bound !== '1') {
            style.dataset.bound = '1';
            style.addEventListener('change', () => {
                if (OWNER_MEDIA_SCAN_READY) renderOwnerCreateReview(prefix);
            });
        }
    });
}

function renderOwnerBatchResults(results, label = '视频', prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const resultDiv = getOwnerEl(prefix, 'promoVideoResult');
    const batchListDiv = getOwnerEl(prefix, 'batchVideoList');
    const batchItemsDiv = getOwnerEl(prefix, 'batchVideoItems');
    if (!resultDiv || !batchListDiv || !batchItemsDiv) return;

    batchItemsDiv.innerHTML = '';
    const firstSuccess = (results || []).find(r => r.success);
    if (firstSuccess) {
        setMediaPreview(getOwnerEl(prefix, 'promoVideoPlayer'), firstSuccess.media_id ? firstSuccess : firstSuccess.video_path);
    }
    resultDiv.style.display = 'block';
    batchListDiv.style.display = 'block';

    (results || []).forEach((item, idx) => {
        const itemDiv = document.createElement('div');
        itemDiv.style = "display:flex; justify-content:space-between; align-items:center; background:var(--card2); padding:10px; border:1px solid var(--border); border-radius:8px";

        const nameSpan = document.createElement('span');
        nameSpan.style = "color:var(--text); font-size:12px";
        const statusStr = item.success ? '<span style="color:#10B981;font-weight:600">成功</span>' : '<span style="color:#EF4444;font-weight:600">失败</span>';
        safeSetHTML(nameSpan, `🎬 <b>${label} ${idx + 1}</b>: ${escapeHtml(item.name || '')} (${statusStr})`);

        const actionGroup = document.createElement('div');
        actionGroup.style = "display:flex; gap:8px";

        if (item.success) {
            const playBtn = document.createElement('button');
            playBtn.className = "btn btn-secondary";
            playBtn.style = "padding:4px 10px; font-size:11px; height:26px; border:1px solid var(--border); cursor:pointer";
            playBtn.textContent = "▶️ 播放";
            playBtn.onclick = () => {
                setMediaPreview(getOwnerEl(prefix, 'promoVideoPlayer'), item.media_id ? item : item.video_path);
                getOwnerEl(prefix, 'promoVideoPlayer').play();
                showToast(`切换至${label}: ${item.name}`, 'info');
            };
            actionGroup.appendChild(playBtn);

            const openFolderBtn = document.createElement('button');
            openFolderBtn.className = "btn btn-secondary";
            openFolderBtn.style = "padding:4px 10px; font-size:11px; height:26px; border:1px solid var(--border); cursor:pointer";
            openFolderBtn.textContent = "📁 打开目录";
            openFolderBtn.onclick = () => api('open_folder', {path: item.video_path});
            actionGroup.appendChild(openFolderBtn);
        } else {
            const errSpan = document.createElement('span');
            errSpan.style = "color:var(--warn); font-size:11px";
            errSpan.textContent = item.error || '失败';
            actionGroup.appendChild(errSpan);
        }

        itemDiv.appendChild(nameSpan);
        itemDiv.appendChild(actionGroup);
        batchItemsDiv.appendChild(itemDiv);
    });
}

async function doCreateOwnerPromo(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const details = getOwnerEl(prefix, 'ownerLandDetails').value.trim();
    const style = getOwnerEl(prefix, 'ownerPromoStyle').value;
    const mediaDir = getOwnerEl(prefix, 'ownerPromoMediaDir').value.trim();
    const batchCategorized = getOwnerEl(prefix, 'ownerBatchCategorized')?.checked || false;
    
    if (!details) { showToast('请输入地块基本情况', 'error'); return; }
    if (!mediaDir) { showToast('请输入素材目录', 'error'); return; }
    if (!OWNER_MEDIA_SCAN_READY || OWNER_LAST_SCAN_SIGNATURE !== getOwnerScanSignature(prefix)) {
        showToast('请先扫描并分类素材，再开始合成', 'error');
        setOwnerProgress('Scan', prefix);
        updateOwnerCreateGate(prefix);
        return;
    }
    renderOwnerCreateReview(prefix);
    
    const btn = getOwnerEl(prefix, 'btnCreateOwnerPromo');
    const statusDiv = getOwnerEl(prefix, 'promoRenderStatus');
    const resultDiv = getOwnerEl(prefix, 'promoVideoResult');
    const batchListDiv = getOwnerEl(prefix, 'batchVideoList');
    const batchItemsDiv = getOwnerEl(prefix, 'batchVideoItems');
    
    btn.disabled = true;
    btn.textContent = batchCategorized ? '🚀 正在智能分类合成中，请稍候...' : '🚀 正在一键智能合成中，请稍候...';
    setOwnerProgress('Create', prefix);
    statusDiv.style.color = 'var(--accent2)';
    setStatusText(statusDiv, '⏳ 正在读取素材、根据分类配给组合、调用 AI 大模型创作个性化解说词、合成语音并运行 FFmpeg 渲染，可能需要数分钟，请勿刷新或关闭页面...', 'var(--accent2)');
    resultDiv.style.display = 'none';
    if (batchListDiv) batchListDiv.style.display = 'none';
    if (batchItemsDiv) batchItemsDiv.innerHTML = '';

    try {
        const majorCategory = getOwnerEl(prefix, 'ownerPromoMajorCategory')?.value || 'land';
        const res = await api('create_owner_promo_ui', {
            details: details,
            style: style,
            media_dir: mediaDir,
            batch_categorized: batchCategorized,
            major_category: majorCategory,
            classified_pools: CURRENT_CLASSIFIED_POOLS
        });
        if (res.success) {
            statusDiv.style.color = '#10B981';
            setStatusText(statusDiv, '✅ ' + (res.message || '宣传片合成成功！'), '#10B981');
            renderPromoResultPanels(res);
            
            if (batchCategorized && res.results && res.results.length > 0) {
                // 智能批量分类生成
                renderOwnerBatchResults(res.results, '视频', prefix);
            } else {
                // 普通单视频合成
                setMediaPreview(getOwnerEl(prefix, 'promoVideoPlayer'), res.media_id ? res : res.video_path);
                resultDiv.style.display = 'block';
                if (batchListDiv) batchListDiv.style.display = 'none';
                
                if (res.plan) {
                    const scanRes = await api('scan_media_ui', {media_dir: mediaDir});
                    if (scanRes.success) {
                        renderOwnerStoryboard(scanRes.files, res.plan, prefix);
                    }
                }
            }
            showToast('宣传片合成成功！', 'success');
        } else {
            setStatusText(statusDiv, '❌ 合成失败: ' + (res.error || '未知错误'), '#EF4444');
            showToast(res.error, 'error');
        }
    } catch (err) {
        setStatusText(statusDiv, '❌ 网络请求异常，请重试。', '#EF4444');
        showToast('合成异常', 'error');
    } finally {
        btn.disabled = false;
        updateOwnerCreateGate(prefix);
        setOwnerProgress(OWNER_MEDIA_SCAN_READY ? 'Review' : 'Info', prefix);
    }
}

async function doOwnerSmartMix(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const details = getOwnerEl(prefix, 'ownerLandDetails').value.trim();
    const style = getOwnerEl(prefix, 'ownerPromoStyle').value;
    const mediaDir = getOwnerEl(prefix, 'ownerPromoMediaDir').value.trim();
    const majorCategory = getOwnerEl(prefix, 'ownerPromoMajorCategory')?.value || 'land';
    const mixCount = Number(getOwnerEl(prefix, 'ownerSmartMixCount')?.value || 3);
    const sceneSeconds = Number(getOwnerEl(prefix, 'ownerSmartMixSeconds')?.value || 4);
    const bgmDir = getOwnerEl(prefix, 'ownerSmartMixBgmDir')?.value.trim() || '';

    if (!details) { showToast('请输入地块基本情况', 'error'); return; }
    if (!mediaDir) { showToast('请输入素材目录', 'error'); return; }
    if (!OWNER_MEDIA_SCAN_READY || OWNER_LAST_SCAN_SIGNATURE !== getOwnerScanSignature(prefix)) {
        showToast('请先扫描并分类素材，再开始智能混剪', 'error');
        setOwnerProgress('Scan', prefix);
        updateOwnerCreateGate(prefix);
        return;
    }

    const btn = getOwnerEl(prefix, 'btnOwnerSmartMix');
    const statusDiv = getOwnerEl(prefix, 'promoRenderStatus');
    const resultDiv = getOwnerEl(prefix, 'promoVideoResult');
    const batchListDiv = getOwnerEl(prefix, 'batchVideoList');
    const batchItemsDiv = getOwnerEl(prefix, 'batchVideoItems');
    const oldText = btn.textContent;

    btn.disabled = true;
    btn.textContent = '🎛 正在智能混剪中...';
    setOwnerProgress('Create', prefix);
    statusDiv.style.color = 'var(--accent2)';
    setStatusText(statusDiv, `⏳ 正在按分类池随机抽取素材、随机截取视频片段、生成旁白并添加随机转场，预计生成 ${mixCount} 条混剪宣传片...`, 'var(--accent2)');
    resultDiv.style.display = 'none';
    if (batchListDiv) batchListDiv.style.display = 'none';
    if (batchItemsDiv) batchItemsDiv.innerHTML = '';

    try {
        const res = await api('owner_smart_mix_ui', {
            details,
            style,
            media_dir: mediaDir,
            major_category: majorCategory,
            classified_pools: CURRENT_CLASSIFIED_POOLS,
            mix_count: mixCount,
            scene_seconds: sceneSeconds,
            bgm_dir: bgmDir
        });
        if (res.success) {
            statusDiv.style.color = '#10B981';
            setStatusText(statusDiv, '✅ ' + (res.message || '智能混剪完成！'), '#10B981');
            renderPromoResultPanels(res);
            renderOwnerBatchResults(res.results || [], '混剪', prefix);
            showToast('智能混剪完成！', 'success');
        } else {
            const errMsg = res.error || res.message || '智能混剪未生成成功视频，请检查素材、FFmpeg/TTS 或背景音乐目录。';
            statusDiv.style.color = '#EF4444';
            setStatusText(statusDiv, '❌ 智能混剪失败: ' + errMsg, '#EF4444');
            if (res.results && res.results.length) renderOwnerBatchResults(res.results, '混剪', prefix);
            showToast(errMsg, 'error');
        }
    } catch (err) {
        statusDiv.style.color = '#EF4444';
        setStatusText(statusDiv, '❌ 智能混剪请求异常，请检查后端服务日志。', '#EF4444');
        showToast('智能混剪异常', 'error');
        console.error(err);
    } finally {
        btn.disabled = false;
        btn.textContent = oldText;
        updateOwnerCreateGate(prefix);
        setOwnerProgress(OWNER_MEDIA_SCAN_READY ? 'Review' : 'Info', prefix);
    }
}

function renderOwnerStoryboard(files, plan, prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    var board = getOwnerEl(prefix, 'ownerStoryboard'); 
    if(!board || !plan) return; 
    board.innerHTML = ''; 
    plan.script.forEach((scene, i) => { 
        var div = document.createElement('div'); 
        div.style='background:var(--card2);padding:12px;border:1px solid var(--border);border-radius:12px;font-size:12px;display:flex;flex-direction:column;gap:8px'; 
        var f = files[i % files.length]; 
        
        var mediaHtml = '';
        if (f) {
            if (f.type === 'video') {
                mediaHtml = `<video src="${escapeHtml(promoMediaUrl(f))}" style="width:100%;height:140px;object-fit:cover;border-radius:8px;background:#000" controls preload="metadata"></video>`;
            } else {
                mediaHtml = `<img alt="媒体素材预览" src="${escapeHtml(promoMediaUrl(f))}" style="width:100%;height:140px;object-fit:cover;border-radius:8px;background:#000">`;
            }
        }
        
        var visual = scene.visual || scene.content || '';
        var audio = scene.audio || '';
        
        safeSetHTML(div, `
            ${mediaHtml}
            <div style="font-weight:bold;color:var(--accent);font-size:13px">第 ${(scene.scene_num||i+1)} 幕</div>
            <div style="color:var(--text);line-height:1.4">🎬 <b>画面：</b>${escapeHtml(visual)}</div>
            ${audio ? `<div style="color:var(--accent2);line-height:1.4">🎙️ <b>旁白：</b>${escapeHtml(audio)}</div>` : ''}
        `);
        board.appendChild(div); 
    }); 
}

async function doRegenPlanFromMedia() {
    const mediaDir = document.getElementById('promoMediaDir').value.trim();
    if (!mediaDir) { showToast('请输入或选择素材目录！', 'error'); return; }
    
    const btn = document.getElementById('btnRegenPlan');
    const oldHtml = btn.innerHTML;
    btn.disabled = true;
    safeSetHTML(btn, '<span class="spinner"></span> 正在解析画面并重写旁白...');
    
    try {
        const res = await api('regen_promo_plan_from_media_ui', {media_dir: mediaDir});
        if (res.success) {
            if (res.plan) {
                CURRENT_PROMO_PLAN = res.plan;
                const scanRes = await api('scan_media_ui', {media_dir: mediaDir});
                if (scanRes.success) {
                    renderStoryboard(scanRes.files);
                }
            }
            showToast('旁白脚本已成功根据真实拍摄画面重新匹配并生成！', 'success');
        } else {
            showToast('重写旁白脚本失败: ' + res.error, 'error');
        }
    } catch (e) {
        showToast('请求异常: ' + e, 'error');
    } finally {
        btn.disabled = false;
        safeSetHTML(btn, oldHtml);
    }
}

/* ====================================================
   Mode C: 批量模板视频生成逻辑
   ==================================================== */

function applyBatchTemplate() {
    const select = document.getElementById('batchTemplateSelect');
    const textarea = document.getElementById('batchTemplateText');
    if (!select || !textarea) return;
    
    const templates = {
        zhaoshang: "重磅招商！位于{位置}的{面积}亩{土地性质}正式对外合作。这里交通便利，区位优势明显。该地块平整且水源充足，非常适合发展{意向项目}，周边已配有{周边协同}。诚邀各位老板咨询合作！",
        fengguang: "带你看看我们位于{位置}的生态示范农场，总面积共{面积}亩。在这片优质的{土地性质}上，主打农产品{意向项目}长势喜人。项目与周边{周边协同}深度共建，欢迎大家前来考察合作！"
    };
    
    if (select.value && templates[select.value]) {
        textarea.value = templates[select.value];
    } else if (select.value === 'custom') {
        textarea.value = '';
    }
}

function loadDemoBatchData() {
    const grid = document.getElementById('batchDataGrid');
    if (!grid) return;
    grid.value = "位置,面积,土地性质,意向项目,周边协同,素材子文件夹\n" +
                 "四川成都温江,120,高标准水田,现代智能化水稻,绿色米仓加工厂,chengdu_01\n" +
                 "山东寿光,85,日光大棚旱地,精细化无公害蔬菜,冷链物流中心,shandong_02\n" +
                 "浙江杭州西湖,50,缓坡山地,有机雨前龙井茶,生态茶旅文创园,hangzhou_03";
}

async function selectBatchPromoFolder() {
    const res = await api('select_folder_ui');
    if (res.success && res.path) {
        document.getElementById('batchPromoMediaDir').value = res.path;
        showToast('已选择文件夹: ' + res.path.split('/').pop(), 'success');
    } else if (res.error && res.error !== 'canceled') {
        showToast(res.error, 'error');
    }
}

async function doCreateBatchPromo() {
    const templateText = document.getElementById('batchTemplateText').value.trim();
    const style = document.getElementById('batchPromoStyle').value;
    const dataGrid = document.getElementById('batchDataGrid').value.trim();
    const mediaDir = document.getElementById('batchPromoMediaDir').value.trim();
    
    if (!templateText) { showToast('请输入或选择解说模板', 'error'); return; }
    if (!dataGrid) { showToast('请输入批量数据表格', 'error'); return; }
    if (!mediaDir) { showToast('请输入素材父级目录', 'error'); return; }
    
    // 解析表格数据 (支持 CSV/TSV)
    const lines = dataGrid.split('\n').map(l => l.trim()).filter(l => l.length > 0);
    if (lines.length < 2) {
        showToast('表格数据行数不足，请包含表头和至少一行数据', 'error');
        return;
    }
    
    // 解析表头
    const delimiter = lines[0].includes('\t') ? '\t' : (lines[0].includes(',') ? ',' : '，');
    const headers = lines[0].split(delimiter).map(h => h.trim());
    
    const dataList = [];
    for (let i = 1; i < lines.length; i++) {
        const cols = lines[i].split(delimiter).map(c => c.trim());
        const row = {};
        headers.forEach((h, idx) => {
            row[h] = cols[idx] || '';
        });
        dataList.push(row);
    }
    
    const btn = document.getElementById('btnCreateBatchPromo');
    const statusDiv = getPromoSharedEl('promoRenderStatus');
    const resultDiv = getPromoSharedEl('promoVideoResult');
    const batchListDiv = getOwnerEl('promo', 'batchVideoList') || document.getElementById('promo_batchVideoList');
    const batchItemsDiv = getOwnerEl('promo', 'batchVideoItems') || document.getElementById('promo_batchVideoItems');
    
    btn.disabled = true;
    btn.textContent = '🚀 正在批量合成中...';
    statusDiv.style.color = 'var(--accent2)';
    setStatusText(statusDiv, `⏳ 正在初始化批量任务，共计 ${dataList.length} 个视频，可能耗时较长，请勿刷新或关闭页面...`, 'var(--accent2)');
    resultDiv.style.display = 'none';
    batchListDiv.style.display = 'none';
    batchItemsDiv.innerHTML = '';
    
    try {
        const res = await api('batch_create_promo_ui', {
            template: templateText,
            style: style,
            data_list: dataList,
            media_dir: mediaDir
        });
        
        if (res.success) {
            setStatusText(statusDiv, `✅ 批量宣传片合成完成！成功生成 ${res.results.length} 个视频。`, '#10B981');
            
            if (res.results && res.results.length > 0) {
                // 默认播放第一个成功的视频
                const firstSuccess = res.results.find(r => r.success);
                if (firstSuccess) {
                    setMediaPreview(getPromoSharedEl('promoVideoPlayer'), firstSuccess.media_id ? firstSuccess : firstSuccess.video_path);
                }
                resultDiv.style.display = 'block';
                batchListDiv.style.display = 'block';
                
                res.results.forEach((item, idx) => {
                    const itemDiv = document.createElement('div');
                    itemDiv.style = "display:flex; justify-content:space-between; align-items:center; background:var(--card2); padding:10px; border:1px solid var(--border); border-radius:8px";
                    
                    const nameSpan = document.createElement('span');
                    nameSpan.style = "color:var(--text); font-size:12px";
                    const statusStr = item.success ? '<span style="color:#10B981;font-weight:600">成功</span>' : '<span style="color:#EF4444;font-weight:600">失败</span>';
                    safeSetHTML(nameSpan, `🎬 <b>视频 ${idx + 1}</b>: ${item.name} (${statusStr})`);
                    
                    const actionGroup = document.createElement('div');
                    actionGroup.style = "display:flex; gap:8px";
                    
                    if (item.success) {
                        const playBtn = document.createElement('button');
                        playBtn.className = "btn btn-secondary";
                        playBtn.style = "padding:4px 10px; font-size:11px; height:26px; border:1px solid var(--border); cursor:pointer";
                        playBtn.textContent = "▶️ 播放";
                        playBtn.onclick = () => {
                            setMediaPreview(getPromoSharedEl('promoVideoPlayer'), item.media_id ? item : item.video_path);
                            document.getElementById('promoVideoPlayer').play();
                            showToast(`切换至视频: ${item.name}`, 'info');
                        };
                        actionGroup.appendChild(playBtn);
                        
                        const openFolderBtn = document.createElement('button');
                        openFolderBtn.className = "btn btn-secondary";
                        openFolderBtn.style = "padding:4px 10px; font-size:11px; height:26px; border:1px solid var(--border); cursor:pointer";
                        openFolderBtn.textContent = "📁 打开目录";
                        openFolderBtn.onclick = () => {
                            api('open_folder', {path: item.video_path});
                        };
                        actionGroup.appendChild(openFolderBtn);
                    } else {
                        const errSpan = document.createElement('span');
                        errSpan.style = "color:var(--warn); font-size:11px";
                        errSpan.textContent = item.error || '失败';
                        actionGroup.appendChild(errSpan);
                    }
                    
                    itemDiv.appendChild(nameSpan);
                    itemDiv.appendChild(actionGroup);
                    batchItemsDiv.appendChild(itemDiv);
                });
            }
            showToast('批量合成处理完毕！', 'success');
        } else {
            setStatusText(statusDiv, '❌ 批量合成失败: ' + (res.error || '未知错误'), '#EF4444');
            showToast(res.error, 'error');
        }
    } catch (err) {
        setStatusText(statusDiv, '❌ 批量请求异常，请检查后端服务日志。', '#EF4444');
        showToast('请求异常', 'error');
        console.error(err);
    } finally {
        btn.disabled = false;
        btn.textContent = '🚀 开始批量一键合成';
    }
}

function onOwnerMajorCategoryChange(prefix, silent = false) {
    // If the first argument is boolean (silent), swap them for backward compatibility
    if (typeof prefix === 'boolean') {
        silent = prefix;
        prefix = undefined;
    }
    prefix = getActiveOwnerPrefix(prefix);
    const select = getOwnerEl(prefix, 'ownerPromoMajorCategory');
    const textarea = getOwnerEl(prefix, 'ownerLandDetails');
    if (!select || !textarea) return;
    
    const value = select.value;
    const templates = {
        land: `【基本信息】资源标题：[平整成片千亩良田出租]，产业类型：[基本农田/一般农田/园地]，产业用途：[粮食/水果花卉/复合种养]，面积/规模：[100亩]，流转主体：[个人/合作社/企业]，流转/交易方式：[出租/转让/合作]，出租租金：[500元/亩/年]，合同总年限/剩余年限：[20年]。\n\n【特定特征】土质类型：[沙壤土/黑土]，地块形状：[规则方形/长条形]，平整度：[完全平整/缓坡]，土质肥力：[二级（高肥力）]；道路情况：[水泥路/柏油路]，主干道距离：[1km以内]，通行条件：[农用货车可达/挂车可达]；水源保障：[地下水/蓄水池/河流水]，电力保障：[三相电]，排灌情况：[提灌/喷灌/滴灌]；管理设施：[围栏/看护房/监控覆盖]，政策支持：[种植补贴/技术扶持]。`,

        water: `【基本信息】资源标题：[优质精养鱼塘水库出租]，产业类型：[鱼塘/水库/虾蟹塘]，产业用途：[水产养殖/复合种养]，面积/规模：[50亩]，流转主体：[村集体/合作社]，流转/交易方式：[出租]，出租租金：[800元/亩/年]，剩余年限：[15年]。\n\n【特定特征】水域类型：[鱼塘/水库]，水源来源：[山泉水/河流引水/地下水]，池塘个数：[5个]，平均每个鱼塘面积：[10亩]，平均水深：[2.5米]；基础设施：[增氧设备/投喂设备/进出水系统/堤坝/监控全覆盖]；配套设施：[管理房/仓储房/三相电/道路货车可通行/通网络/通自来水]，周边可利用土地面积：[0-5亩]，是否有养殖许可证：[有/无]。`,

        farmhouse: `【基本信息】资源标题：[独门独户精美独栋院落出租]，产业类型：[独栋院落/联排农房]，建筑面积：[200平方米]，流转主体：[个人]，流转/交易方式：[出租]，出租租金：[3万元/整栋/年]。\n\n【特定特征】房屋类型：[独栋院落]，权属情况：[自有产权]，房屋结构：[砖混/框架]，房屋层数：[2层]，建造年代：[2010-2020年]，房间数量：[4室]，房屋朝向：[朝南]；院落面积：[150平方米]，可种土地面积：[2亩]，可用鱼塘面积：[0.5亩]；户型布局：[4室2厅2卫]，装修情况：[精装修/简单装修]，家具家电配置：[床/沙发/电视/空调/冰箱/热水器]，配套设施：[自来水/电/网络/燃气]；用途限制：[居住/民宿]，现状：[空置]，环境特点：[独门独户/视野景观开阔/停车方便]，是否可改建：[可以]。`,

        farm: `【基本信息】资源标题：[配套成熟生态休闲体验农场整体流转]，产业类型：[休闲农场]，总面积/规模：[150亩]，流转主体：[企业/合作社]，流转/交易方式：[转让/出租/合作]。\n\n【特定特征】权属情况：[合作社]，整体规划：[有规划]，现有业态：[种植/养殖/旅游/餐饮]，土地类型：[耕地/林地/水域]；通行条件：[农用货车可达/挂车可达]，水源保障：[自来水/蓄水池/河流水]，电力保障：[三相电/两相电]；种植区面积：[100亩]，娱乐区面积：[20亩]，建筑区面积：[2000平方米]；设施设备：[住宿/餐饮/娱乐/体验活动]，农场配套：[技术指导/市场对接]，经营状况：[正常运营/建设中]，转让内容：[土地/房屋/设备/经营权]。`,

        facility: `【基本信息】资源标题：[高标准连栋钢架温室大棚冷库出租]，产业类型：[大棚/温室/冷库/仓储]，设施面积/规模：[30亩]，流转主体：[企业]，流转/交易方式：[出租/合作]。\n\n【特定特征】设施类型：[大棚/温室/冷库/加工厂]，通行条件：[挂车可达/农用货车可达]，水源保障：[自来水/地下水/蓄水池]，电力保障：[三相电]，配套设施：[水电齐全/道路通畅/排水通畅/网络覆盖/宿舍/办公楼]，当前使用状态：[闲置/使用中]，适合产业：[种植/加工/仓储物流]，可改造性：[完好可直接使用]；大棚类型：[单体/连栋]，骨架材料：[钢架]，覆盖材料：[塑料薄膜/阳光板]，顶高：[3.5米]，肩高：[2.2米]，大棚个数：[20个]，大棚跨度：[8米]，大棚配置：[通风系统/温控系统/遮阳系统/灌溉系统]；冷库类型：[储藏型冷库]，冷库容量：[50吨]，冷库温度范围：[-5至10℃]。`,
        
        demand: `【基本信息】需求标题：[寻租千亩农田用于蔬菜种植]，意向资源类型：[土地/水域/农房/农场/设施]，意向区域：[四川成都及周边]，面积要求：[500-1000亩]，流转主体：[农业企业]，交易/合作方式：[承租/求购]，预算资金：[最高600元/亩/年]，意向合作年限：[15年以上]。\n\n【配套及要求】配套设施要求：[必须通三相电，大车能进出]，水源排灌要求：[水源必须充足，有提灌站或靠近河道]，土质地貌要求：[平整的沙壤土优先]；意向项目计划：[拟建现代化设施农业大棚，开展无公害蔬菜种植及冷链配送]；其他补充：[希望能有政策种植补贴，村集体统一流转优先]。`
    };
    
    if (templates[value]) {
        textarea.value = templates[value];
    }
    if (silent) {
        setOwnerMediaDirFeedback('', '', prefix);
        updateOwnerCreateGate(prefix);
        return;
    }
    invalidateOwnerScan('资源大类已变化，请重新扫描分类', prefix);
    updateOwnerCreateGate(prefix);
}

function clearOwnerLandDetails(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const textarea = getOwnerEl(prefix, 'ownerLandDetails');
    if (!textarea) return;
    textarea.value = '';
    updateOwnerCreateGate(prefix);
    showToast('已清空模板，可直接粘贴业主原始文案', 'info');
}

function copyOwnerLandDetails(prefix) {
    prefix = getActiveOwnerPrefix(prefix);
    const text = getOwnerEl(prefix, 'ownerLandDetails')?.value.trim() || '';
    if (!text) {
        showToast('内容为空，无需复制', 'warn');
        return;
    }
    navigator.clipboard.writeText(text).then(() => {
        showToast('已复制到剪贴板！', 'success');
    }).catch(err => {
        showToast('复制失败，请手动选择复制', 'error');
    });
}

if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", () => renderPromoOpsBoard()); } else { renderPromoOpsBoard(); }
