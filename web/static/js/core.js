/* Agri-Studio Core JS Logic - Refactored for Safety and Performance */

function loadScriptOnce(src) {
    const existing = document.querySelector(`script[data-agri-src="${src}"]`);
    if (existing && existing.dataset.loaded === '1') return Promise.resolve();
    if (existing && existing._agriPromise) return existing._agriPromise;
    const script = existing || document.createElement('script');
    script.dataset.agriSrc = src;
    script.src = src;
    const promise = new Promise((resolve, reject) => {
        script.onload = () => {
            script.dataset.loaded = '1';
            resolve();
        };
        script.onerror = () => reject(new Error('脚本加载失败: ' + src));
    });
    script._agriPromise = promise;
    if (!existing) document.head.appendChild(script);
    return promise;
}

window.ensureXlsx = function() {
    if (window.XLSX) return Promise.resolve(window.XLSX);
    return loadScriptOnce('/static/js/xlsx.full.min.js').then(() => window.XLSX);
};

window.ensureHtml2Pdf = function() {
    if (typeof window.html2pdf === 'function') return Promise.resolve(window.html2pdf);
    return loadScriptOnce('/static/js/html2pdf.bundle.min.js').then(() => window.html2pdf);
};

let JOB = {};
let CURRENT_STEP = 1;
let logInterval = null;
let grokLogInterval = null;
let CURRENT_PROMO_PLAN = null;
let POLICY_PLANS = [];
let POLICY_VIDEO_PROMPTS = [];
let currentAudio = null;

const TABS_CONFIG = [
    {
        id: 'daily-ops',
        label: '📊 业务统筹（XY）',
        subtabs: [
            { id: 'ops-cockpit', label: '📊 业务统筹总控', url: '/tabs/daily_ops.html?v=20261127_cost_mgmt', initName: 'initOpsCockpitTab' },
            { id: 'robot-audit', label: '🛡️ 7大机器人监控与审计', url: '/tabs/robot_audit_center.html?v=20261127_cost_mgmt', initName: 'initRobotAuditTab' },
            { id: 'daily-ops-history', label: '📜 完整运行历史', url: '/tabs/daily_ops_history.html', initName: 'initDailyOpsHistoryTab' }
        ]
    },
    {
        id: 'resource-commodity',
        label: '📦 产业资源管理（AR）',
        subtabs: [
            { id: 'resource-management', label: '🗂️ 产业资源管理', url: '/tabs/resource_management.html?v=20261207_moments16', initName: 'initResourceManagementTab' },
            { id: 'mini-program', label: '📱 微信小程序同步', url: '/tabs/miniprogram.html', initName: 'initMiniProgramTab' },
            { id: 'resource-history', label: '📜 完整运行历史', url: '/tabs/resource_history.html', initName: 'initResourceHistoryTab' }
        ]
    },
    {
        id: 'content-acquisition',
        label: '🎬 短视频矩阵（AM）',
        subtabs: [
            { id: 'content-router', label: '① 增长总控', url: '/tabs/content_router.html?v=20261111_pathc_fix', initName: 'initContentRouterTab' },
            { id: 'content-planning-hub', label: '② 选题与脚本', url: '/tabs/content_planning_hub.html?v=20260823_ia_v1' },
            { id: 'asr-video-pipeline', label: '③ 分镜与素材', url: '/tabs/asr_video_workflow.html?v=20260724_image_key_no_comfy', initName: 'initAsrVideoWorkflowTab' },
            { id: 'ai-fast-mix', label: '④ 成片与发布', url: '/tabs/ai_fast_mix.html?v=20261111_unifypub', initName: 'initAiFastMixTab' },
            { id: 'matrix-history', label: '📜 完整运行历史', url: '/tabs/matrix_history.html', initName: 'initMatrixHistoryTab' },
            { id: 'hotspot-collection', label: '热点二创', url: '/tabs/hotspot.html', initName: 'initHotspotTab', hidden: true },
            { id: 'agri-tech', label: '农技科普', url: '/tabs/agri.html', initName: 'initAgriTab', hidden: true },
            { id: 'promo-workflow', label: '资源宣传', url: '/tabs/promo.html', hidden: true }
        ]
    },
    {
        id: 'client-conversion',
        label: '🤝 微信客户维护（CC）',
        subtabs: [
            { id: 'wechat-automation', label: '💬 微信客户端沟通', url: '/tabs/wechat.html', initName: 'initWechatTab' },
            { id: 'resource-loop', label: '🔁 八步闭环总控', url: '/tabs/resource_loop.html?v=20260921_fw_v8', initName: 'initResourceLoopTab' },
            { id: 'v2r-land', label: '🌾 土地流转撮合', url: '/tabs/v2r_land.html?v=20260918_v2r_init', initName: 'initV2RLandTab' },
            { id: 'conversion-history', label: '📜 完整运行历史', url: '/tabs/conversion_history.html', initName: 'initConversionHistoryTab' }
        ]
    },
    {
        id: 'foreign-trade-growth',
        label: '🌍 外贸经营管理（FT）',
        sharedSubtabContent: true,
        sharedContentId: 'ft-selection',
        subtabs: [
            { id: 'ft-selection', label: '选品建档', flow: 'selection', url: '/tabs/foreign_trade_growth.html?v=20261112_money', initName: 'initForeignTradeGrowthTab' },
            { id: 'ft-distribution', label: '领英获客', flow: 'distribution', url: '/tabs/foreign_trade_growth.html?v=20261112_money', initName: 'initForeignTradeGrowthTab' },
            { id: 'ft-leads', label: '商机提取', flow: 'leads', url: '/tabs/foreign_trade_growth.html?v=20261112_money', initName: 'initForeignTradeGrowthTab' },
            { id: 'ft-followup', label: '私信跟进', flow: 'followup', url: '/tabs/foreign_trade_growth.html?v=20261112_money', initName: 'initForeignTradeGrowthTab' },
            { id: 'ft-deal', label: '报价成交', flow: 'deal', url: '/tabs/foreign_trade_growth.html?v=20261112_money', initName: 'initForeignTradeGrowthTab' },
            { id: 'ft-delivery', label: '订单交付', flow: 'delivery', url: '/tabs/foreign_trade_growth.html?v=20261112_money', initName: 'initForeignTradeGrowthTab' },
            { id: 'ft-review', label: '经营复盘', flow: 'review', url: '/tabs/foreign_trade_growth.html?v=20261112_money', initName: 'initForeignTradeGrowthTab' },
            { id: 'ft-history', label: '📜 完整运行历史', flow: 'history', url: '/tabs/foreign_trade_growth.html?v=20261112_money', initName: 'initForeignTradeGrowthTab' }
        ]
    },
    {
        id: 'short-drama-studio',
        label: '🎬 产业短剧平台（SD）',
        sharedSubtabContent: true,
        sharedContentId: 'sd-script',
        subtabs: [
            { id: 'sd-script', label: '剧本梗概', dramaTab: 'script', url: '/tabs/short_drama_studio.html?v=20261128_sd_audit_fix', initName: 'initShortDramaTab' },
            { id: 'sd-actors', label: '角色资产', dramaTab: 'actors', url: '/tabs/short_drama_studio.html?v=20261128_sd_audit_fix', initName: 'initShortDramaTab' },
            { id: 'sd-prompts', label: '镜头分镜', dramaTab: 'prompts', url: '/tabs/short_drama_studio.html?v=20261128_sd_audit_fix', initName: 'initShortDramaTab' },
            { id: 'sd-gates', label: '🎬 导演闸门', dramaTab: 'gates', url: '/tabs/short_drama_studio.html?v=20261128_sd_audit_fix', initName: 'initShortDramaTab' },
            { id: 'sd-qa', label: '质量审查', dramaTab: 'qa', url: '/tabs/short_drama_studio.html?v=20261128_sd_audit_fix', initName: 'initShortDramaTab' },
            { id: 'sd-history', label: '📜 完整运行历史', dramaTab: 'history', url: '/tabs/short_drama_studio.html?v=20261128_sd_audit_fix', initName: 'initShortDramaTab' }
        ]
    },
    {
        id: 'video-ops-assistant',
        label: '📺 短视频运营助手（VO）',
        subtabs: [
            { id: 'voa-account-ops', label: '📊 账号运营', url: '/tabs/creator.html?v=20260920_voa', initName: 'initCreatorTab' },
            { id: 'voa-exposure', label: '🎯 账号数据与智能获客中枢', url: '/tabs/exposure.html?v=20261026_growth_hub', initName: 'initExposureTab' },
            { id: 'matrix-social', label: '💬 矩阵获客社交', url: '/tabs/matrix_social.html?v=20261027_social_vo', initName: 'initSocialTab' },
            { id: 'voa-history', label: '📜 完整运行历史', url: '/tabs/video_ops_history.html', initName: 'initVideoOpsHistoryTab' }
        ]
    },
    {
        id: 'old-photo-studio',
        label: '🎞️ 老照片工坊（OP）',
        url: '/tabs/old_photo_studio.html?v=20261023',
        initName: 'initOldPhotoTab'
    },
    {
        id: 'emoji-custom-studio',
        label: '😺 表情包定制（EM）',
        url: '/tabs/emoji_custom_studio.html?v=20261112_documents',
        initName: 'initEmojiCustomTab'
    },
    {
        id: 'brainstorm-ai',
        label: '🌩️ 风暴AI',
        subtabs: [
            { id: 'brainstorm-chat', label: '🌩️ 头脑风暴', url: '/tabs/brainstorm.html?v=20260728_roundtable', initName: 'initBrainstormTab' }
        ]
    },
    {
        id: 'advanced-tools',
        label: '⚙️ 高级工具',
        subtabs: [
            { id: 'knowledge-base', label: '📚 飞书知识库', url: '/tabs/knowledge.html?v=20261023_layout_rebalance', initName: 'initKnowledgeTab' },
            { id: 'audit-qa', label: '✅ QA 内容审核', url: '/tabs/audit_center.html', initName: 'initAuditCenterTab' },
            { id: 'audit-video-review', label: '🎬 视频评审', url: '/tabs/audit_center.html', initName: 'initAuditCenterTab' },
            { id: 'audit-recovery', label: '🔧 Recovery 自愈', url: '/tabs/audit_center.html', initName: 'initAuditCenterTab' },
            { id: 'audit-cost', label: '💰 Cost 成本ROI', url: '/tabs/audit_center.html', initName: 'initAuditCenterTab' },
            { id: 'audit-evolution', label: '🧬 Evolution 进化', url: '/tabs/audit_center.html', initName: 'initAuditCenterTab' },
            { id: 'loop-map-view', label: '🔁 七大闭环视图', url: '/tabs/loop_map.html?v=20260917_hermes_duty', initName: 'initLoopMapTab' }
        ]
    }
];

const LEGACY_TAB_MAP = {
    'ops-cockpit': 'daily-ops',
    'robot-audit': 'daily-ops',
    'foreign-trade-roadmap': 'foreign-trade-growth',
    'ft-selection': 'foreign-trade-growth',
    'ft-content': 'foreign-trade-growth',
    'ft-distribution': 'foreign-trade-growth',
    'ft-leads': 'foreign-trade-growth',
    'ft-followup': 'foreign-trade-growth',
    'ft-deal': 'foreign-trade-growth',
    'ft-delivery': 'foreign-trade-growth',
    'ft-review': 'foreign-trade-growth',
    'content-router': 'content-acquisition',
    'crLoopSection': 'content-acquisition',
    'content-planning-hub': 'content-acquisition',
    'content-factory': 'content-acquisition',
    'hotspot-collection': 'content-acquisition',
    'agri-tech': 'content-acquisition',
    'promo-workflow': 'content-acquisition',
    'asr-video-pipeline': 'content-acquisition',
    'ai-fast-mix': 'content-acquisition',
    'resource-management': 'resource-commodity',
    'mini-program': 'resource-commodity',
    'active-mining': 'video-ops-assistant',
    'wechat-automation': 'client-conversion',
    'resource-loop': 'client-conversion',
    'matrix-social': 'video-ops-assistant',
    'v2r-land': 'client-conversion',
    'sd-script': 'short-drama-studio',
    'sd-actors': 'short-drama-studio',
    'sd-prompts': 'short-drama-studio',
    'sd-qa': 'short-drama-studio',
    'sd-gates': 'short-drama-studio',
    'voa-account-ops': 'video-ops-assistant',
    'voa-exposure': 'video-ops-assistant',
    'voa-history': 'video-ops-assistant',
    'daily-ops-history': 'daily-ops',
    'resource-history': 'resource-commodity',
    'matrix-history': 'content-acquisition',
    'conversion-history': 'client-conversion',
    'sd-history': 'short-drama-studio',
    'ft-history': 'foreign-trade-growth',
    'labor-budget-manager': 'labor-budget-manager',
    'old-photo-studio': 'old-photo-studio',
    'emoji-custom-studio': 'emoji-custom-studio',
    'creator-management': 'video-ops-assistant',
    'exposure-automation': 'video-ops-assistant',
    'knowledge-base': 'advanced-tools',
    'audit-qa': 'advanced-tools',
    'audit-video-review': 'advanced-tools',
    'audit-recovery': 'advanced-tools',
    'audit-cost': 'advanced-tools',
    'audit-evolution': 'advanced-tools',
    'loop-map-view': 'advanced-tools',
    'brainstorm-chat': 'brainstorm-ai'
};

LEGACY_TAB_MAP[['topic', 'workflow'].join('-')] = 'content-acquisition';
LEGACY_TAB_MAP[['watermark', 'removal'].join('-')] = 'content-acquisition';
LEGACY_TAB_MAP[['planning', 'workflow'].join('-')] = 'content-acquisition';
LEGACY_TAB_MAP[['matrix', 'social'].join('-')] = 'client-conversion';

const LOADED_TABS = new Set();
window.TABS_CONFIG = TABS_CONFIG;
window.LEGACY_TAB_MAP = LEGACY_TAB_MAP;
window.LOADED_TABS = LOADED_TABS;

const MATRIX_PLANNING_TEMPLATES = new Set(['hotspot-collection', 'agri-tech', 'promo-workflow']);
window.MATRIX_PLANNING_TEMPLATES = MATRIX_PLANNING_TEMPLATES;

function goMatrixSub(subId) {
    if (!subId) {
        if (typeof switchTab === 'function') switchTab('content-acquisition');
        return;
    }
    const legacyRedirects = {
        'creator-management': 'voa-account-ops',
        'exposure-automation': 'voa-exposure',
        'active-mining': 'voa-exposure'
    };
    const targetId = legacyRedirects[subId] || subId;
    if (typeof switchTab === 'function') {
        switchTab(targetId);
    }
}
window.goMatrixSub = goMatrixSub;


const IMG_SPEC = '，图片尺寸2160x3840竖屏9:16比例，4K超清画质，写实摄影风格，细节清晰';

function getStudioWriteToken() {
    return document.querySelector('meta[name="agri-studio-token"]')?.content || '';
}

function setStudioWriteToken(token) {
    let meta = document.querySelector('meta[name="agri-studio-token"]');
    if (!meta) {
        meta = document.createElement('meta');
        meta.name = 'agri-studio-token';
        document.head.appendChild(meta);
    }
    meta.content = token || '';
}

const _rawStudioFetch = window.fetch.bind(window);

async function refreshStudioWriteToken() {
    const r = await _rawStudioFetch('/api/write_token', { method: 'GET', headers: { 'Accept': 'application/json' } });
    if (!r.ok) {
        throw new Error(`刷新写入令牌失败 ${r.status}`);
    }
    const data = await r.json();
    if (!data.success || !data.token) {
        throw new Error(data.error || '刷新写入令牌失败');
    }
    setStudioWriteToken(data.token);
    return data.token;
}

// 全局同源写请求令牌守卫：自动注入 X-Agri-Studio-Token 并在令牌失配(403)时无感刷新重试
if (!window.__agriStudioFetchGuarded) {
    window.__agriStudioFetchGuarded = true;
    const TOKEN_RETRY_CODES = new Set([
        'FORBIDDEN_WRITE',
        'FORBIDDEN_READ',
        'AGRI_FORBIDDEN_ORIGIN',
        'PROMO_FORBIDDEN_ORIGIN'
    ]);
    window.fetch = async function(input, init) {
        let reqUrl = null;
        try {
            const rawUrl = typeof input === 'string'
                ? input
                : (input instanceof URL ? input.href : (input && input.url ? input.url : ''));
            if (rawUrl) reqUrl = new URL(rawUrl, window.location.origin);
        } catch (_) {}

        const isSameOrigin = Boolean(reqUrl && reqUrl.origin === window.location.origin);
        if (!isSameOrigin || reqUrl.pathname === '/api/write_token') {
            return _rawStudioFetch(input, init);
        }

        const method = String((init && init.method) || (input instanceof Request ? input.method : 'GET')).toUpperCase();
        const isWriteMethod = method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS';

        const buildInit = (tokenOverride) => {
            const nextInit = init ? { ...init } : {};
            const headers = new Headers(
                (init && init.headers) || (input instanceof Request ? input.headers : undefined) || undefined
            );
            const tk = tokenOverride !== undefined ? tokenOverride : getStudioWriteToken();
            if (tk && (tokenOverride !== undefined || (isWriteMethod && !headers.get('X-Agri-Studio-Token')))) {
                headers.set('X-Agri-Studio-Token', tk);
            }
            nextInit.headers = headers;

            if (tokenOverride && nextInit.body) {
                if (typeof nextInit.body === 'string') {
                    const trimmed = nextInit.body.trim();
                    if (trimmed.startsWith('{') && trimmed.endsWith('}')) {
                        try {
                            const parsed = JSON.parse(nextInit.body);
                            if (parsed && typeof parsed === 'object' && !Array.isArray(parsed) && '_token' in parsed) {
                                parsed._token = tokenOverride;
                                nextInit.body = JSON.stringify(parsed);
                            }
                        } catch (_) {}
                    }
                } else if (typeof FormData !== 'undefined' && nextInit.body instanceof FormData && nextInit.body.has('_token')) {
                    nextInit.body.set('_token', tokenOverride);
                } else if (typeof URLSearchParams !== 'undefined' && nextInit.body instanceof URLSearchParams && nextInit.body.has('_token')) {
                    nextInit.body.set('_token', tokenOverride);
                }
            }
            return nextInit;
        };

        let response = await _rawStudioFetch(input, isWriteMethod ? buildInit() : init);

        const bodyReplayable = !(input instanceof Request && input.bodyUsed) && (
            !init || !init.body ||
            typeof init.body === 'string' ||
            (typeof FormData !== 'undefined' && init.body instanceof FormData) ||
            (typeof URLSearchParams !== 'undefined' && init.body instanceof URLSearchParams) ||
            (typeof Blob !== 'undefined' && init.body instanceof Blob)
        );

        if (response.status === 403 && bodyReplayable) {
            let errData = null;
            try {
                errData = await response.clone().json();
            } catch (_) {}
            if (errData && TOKEN_RETRY_CODES.has(errData.error_code)) {
                try {
                    const freshToken = await refreshStudioWriteToken();
                    let retryInput = input;
                    if (reqUrl.searchParams.has('_token') && (typeof input === 'string' || input instanceof URL)) {
                        const updatedUrl = new URL(reqUrl.href);
                        updatedUrl.searchParams.set('_token', freshToken);
                        retryInput = updatedUrl.pathname + updatedUrl.search + updatedUrl.hash;
                    }
                    response = await _rawStudioFetch(retryInput, buildInit(freshToken));
                } catch (refreshErr) {
                    console.warn('[WriteTokenGuard] 自动刷新写令牌失败:', refreshErr);
                }
            }
        }
        return response;
    };
}

// --- HTML 安全转义工具 ---
function escapeHtml(str) {
    return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

// --- API 交互 (带 HTTP 状态验证及超时处理) ---
async function api(action, data = {}) {
    try {
        const callApi = () => fetch('/api', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Agri-Studio-Token': getStudioWriteToken() },
            body: JSON.stringify({ action, _token: getStudioWriteToken(), ...data })
        });
        let r = await callApi();
        let errorPayload = null;
        if (!r.ok) {
            try {
                errorPayload = await r.clone().json();
            } catch (_) {}
            if (r.status === 403 && errorPayload && (errorPayload.error_code === 'FORBIDDEN_WRITE' || errorPayload.error_code === 'FORBIDDEN_READ' || errorPayload.error_code === 'AGRI_FORBIDDEN_ORIGIN' || errorPayload.error_code === 'PROMO_FORBIDDEN_ORIGIN')) {
                await refreshStudioWriteToken();
                r = await callApi();
            }
        }
        
        if (!r.ok) {
            try {
                errorPayload = errorPayload || await r.clone().json();
            } catch (_) {}
            const message = errorPayload && (errorPayload.error || errorPayload.message)
                ? errorPayload.error || errorPayload.message
                : `HTTP 异常 ${r.status} ${r.statusText}`;
            throw new Error(message);
        }
        
        const res = await r.json();
        return res;
    } catch (e) {
        console.error('API Error:', e);
        showToast(`网络服务异常: ${e.message}`, 'error');
        throw e;
    }
}

// --- Toast 提示 (动态创建和动画展示) ---
function showToast(msg, type = 'success') {
    let container = document.getElementById('toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'toast-container';
        container.style.cssText = 'position: fixed; bottom: 20px; right: 20px; z-index: 9999; display: flex; flex-direction: column; gap: 10px;';
        document.body.appendChild(container);
    }
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.style.cssText = `
        padding: 12px 24px;
        border-radius: 8px;
        font-weight: 600;
        font-size: 14px;
        box-shadow: 0 8px 24px rgba(28,42,34,0.12);
        opacity: 0;
        transform: translateY(20px);
        transition: all 0.3s ease;
    `;
    if (type === 'success') {
        toast.style.background = '#dcfce7';
        toast.style.color = '#14532d';
        toast.style.borderLeft = '4px solid #16a34a';
    } else if (type === 'error') {
        toast.style.background = '#fee2e2';
        toast.style.color = '#7f1d1d';
        toast.style.borderLeft = '4px solid #dc2626';
    } else {
        toast.style.background = '#ffedd5';
        toast.style.color = '#7c2d12';
        toast.style.borderLeft = '4px solid #c2410c';
    }
    toast.innerText = msg;
    container.appendChild(toast);
    
    // 触发动画
    setTimeout(() => {
        toast.style.opacity = '1';
        toast.style.transform = 'translateY(0)';
    }, 10);
    
    // 3秒后移除
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateY(-20px)';
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

// --- 导航与页签切换 (利用 CSS Class 控制显示/隐藏) ---
function findCoreTabId(id) {
    if (!id) return 'daily-ops';
    if (TABS_CONFIG.some(tab => tab.id === id)) return id;
    return LEGACY_TAB_MAP[id] || 'daily-ops';
}

function findSubTab(id) {
    for (const tab of TABS_CONFIG) {
        const sub = tab.subtabs?.find(item => item.id === id);
        if (sub) return { parentId: tab.id, sub };
    }
    return null;
}

async function switchTab(id) {
    if (!id) return;
    if (id === 'active-mining' || id === 'exposure-automation') {
        id = 'voa-exposure';
    }
    const subMatch = findSubTab(id);
    const parentId = subMatch?.parentId || findCoreTabId(id);

    TABS_CONFIG.forEach(tab => {
        const div = document.getElementById(tab.id);
        if (div) {
            if (tab.id === parentId) div.classList.add('active');
            else div.classList.remove('active');
        }
        if (tab.id === parentId) return;
        (tab.subtabs || []).forEach(item => {
            const sub = document.getElementById(item.id);
            if (sub) sub.classList.remove('active');
            const subBtn = document.getElementById(`btnSub_${item.id}`);
            if (subBtn) subBtn.classList.remove('active');
        });
    });

    document.querySelectorAll('.tab-btn').forEach(btn => {
        if (btn.getAttribute('data-tab') === parentId) btn.classList.add('active');
        else btn.classList.remove('active');
    });

    const parent = TABS_CONFIG.find(tab => tab.id === parentId);
    if (parent?.subtabs?.length) {
        let savedSub = safeStorage('get', `agri_studio_subtab_${parentId}`);
        if (savedSub && !parent.subtabs.some(item => item.id === savedSub)) {
            savedSub = null;
        }
        let targetSubId = subMatch?.sub?.id || savedSub || parent.subtabs[0].id;
        // 点父页签时固定落到 ① 日更总控，避免上次停在成片页把流水线打断
        if (parentId === 'content-acquisition' && !subMatch) {
            targetSubId = 'content-router';
        }
        if (parentId === 'content-acquisition' && MATRIX_PLANNING_TEMPLATES.has(targetSubId)) {
            window.__pendingPlanningTemplate = targetSubId;
            targetSubId = 'content-planning-hub';
        }
        if (targetSubId && !parent.subtabs.some(item => item.id === targetSubId)) {
            targetSubId = parent.subtabs.find(item => !item.hidden)?.id || parent.subtabs[0].id;
        }
        if (targetSubId) {
            await switchSubTab(parentId, targetSubId);
        }
    } else if (parent) {
        // 无子页签的独立一级页签（如：老程·造价管理）
        try { localStorage.removeItem(`agri_studio_subtab_${parentId}`); } catch (_) {}
        if (typeof window.loadSingleTabHtml === 'function') {
            await window.loadSingleTabHtml(parentId);
        }
    }

    safeStorage('set', 'agri_studio_tab', parentId);
}

function initTabs() {
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.removeEventListener('click', btn._tabHandler);
        btn._tabHandler = () => switchTab(btn.getAttribute('data-tab'));
        btn.addEventListener('click', btn._tabHandler);
    });

    // URL 深链优先：#parent/sub 或 #subtab，可直达任意子页签（如飞轮）
    let startTab = null;
    const h = (location.hash || '').replace(/^#/, '');
    if (h) {
        const parts = h.split('/').filter(Boolean);
        const candidate = parts.length > 1 ? parts[1] : parts[0];
        if (candidate && (findSubTab(candidate) || findCoreTabId(candidate))) startTab = candidate;
    }
    let savedTab = startTab || safeStorage('get', 'agri_studio_tab') || 'daily-ops';
    switchTab(savedTab);
}

// 记录当前激活的子页签，供切换时调用其清理钩子
let _activeSubTabId = null;

// 通用页签清理：约定各页签可暴露 destroy<Name>Tab()，
// 在切走时停掉轮询计时器，避免后台空转持续打 /api。
function teardownSubTab(subTabId) {
    if (!subTabId) return;
    const sub = findSubTab(subTabId)?.sub;
    const initName = sub?.initName;
    if (!initName) return;
    // initXxxTab -> destroyXxxTab
    const destroyName = initName.replace(/^init/, 'destroy');
    try {
        if (typeof window[destroyName] === 'function') window[destroyName]();
    } catch (err) {
        console.warn(`页签 ${subTabId} 清理钩子执行失败:`, err);
    }
}

async function switchSubTab(parentId, subTabId) {
    let planningTemplate = window.__pendingPlanningTemplate || null;
    if (parentId === 'content-acquisition' && MATRIX_PLANNING_TEMPLATES.has(subTabId)) {
        planningTemplate = subTabId;
        subTabId = 'content-planning-hub';
        window.__pendingPlanningTemplate = planningTemplate;
    }
    const parent = TABS_CONFIG.find(tab => tab.id === parentId);
    const sub = parent?.subtabs?.find(item => item.id === subTabId);
    if (!parent || !sub) return;

    const shared = !!parent.sharedSubtabContent;
    const sameSharedGroup = shared && parent.subtabs.some(item => item.id === _activeSubTabId);

    // 切走前先清理上一个页签的计时器；共用一份 HTML 的 8 流程页签不互相 teardown
    if (_activeSubTabId && _activeSubTabId !== subTabId && !sameSharedGroup) {
        teardownSubTab(_activeSubTabId);
    }

    // 切换按钮高亮
    (parent.subtabs || []).forEach(item => {
        const btn = document.getElementById(`btnSub_${item.id}`);
        if (btn) {
            if (item.id === subTabId) btn.classList.add('active');
            else btn.classList.remove('active');
        }
    });

    // 切换内容面板
    if (!shared) {
        (parent.subtabs || []).forEach(item => {
            const div = document.getElementById(item.id);
            if (div) {
                if (item.id === subTabId) div.classList.add('active');
                else div.classList.remove('active');
            }
        });
    } else {
        const sharedDiv = document.getElementById(parent.sharedContentId || parent.subtabs[0].id);
        if (sharedDiv) sharedDiv.classList.add('active');
    }

    // 动态控制短视频矩阵总控右侧快捷按钮的显隐
    const crActions = document.getElementById('crSubtabNavActions');
    if (crActions) {
        crActions.style.display = (parentId === 'content-acquisition' && subTabId === 'content-router') ? 'flex' : 'none';
    }

    if (parent.subtabs?.some(item => item.id === subTabId)) {
        safeStorage('set', `agri_studio_subtab_${parentId}`, subTabId);
    }
    safeStorage('set', 'agri_studio_tab', parentId);

    _activeSubTabId = subTabId;

    const loadId = shared ? (parent.sharedContentId || parent.subtabs[0].id) : subTabId;
    if (typeof window.loadSingleTabHtml === 'function' && !(shared && LOADED_TABS.has(loadId))) {
        await window.loadSingleTabHtml(loadId);
    }
    if (shared && sub.flow && typeof window.ftSwitchFlow === 'function') {
        window.ftSwitchFlow(sub.flow);
        // 外贸共享流切换时，联动触发对应业务板块的数据拉取
        try {
            if (sub.flow === 'selection' && typeof window.ftLoadOperationsDashboard === 'function') window.ftLoadOperationsDashboard();
            else if (sub.flow === 'distribution' && typeof window.ftLoadSocialOps === 'function') window.ftLoadSocialOps();
            else if (sub.flow === 'followup' && typeof window.ftLoadMemory === 'function') window.ftLoadMemory();
            else if (sub.flow === 'deal' && typeof window.ftLoadCrm === 'function') window.ftLoadCrm();
            else if (sub.flow === 'history' && typeof window.initForeignTradeHistoryTab === 'function') window.initForeignTradeHistoryTab();
        } catch (e) {
            console.warn('[FT Flow Auto-fetch Error]', e);
        }
    }
    if (shared && sub.dramaTab && typeof window.switchDramaSubTab === 'function') {
        window.switchDramaSubTab(sub.dramaTab);
        // 短剧环节切换时，联动刷新短剧资产与状态与历史台账
        try {
            if (typeof window.refreshDramaStatus === 'function') window.refreshDramaStatus();
            if (sub.dramaTab === 'history' && typeof window.initShortDramaHistoryTab === 'function') {
                window.initShortDramaHistoryTab();
            }
        } catch (e) {
            console.warn('[Short Drama Auto-fetch Error]', e);
        }
    }
    if (planningTemplate && typeof window.planningHubOpenTemplate === 'function') {
        window.__pendingPlanningTemplate = null;
        await window.planningHubOpenTemplate(planningTemplate);
    } else if (parentId === 'content-acquisition' && subTabId === 'content-planning-hub' && typeof window.planningHubShowGallery === 'function') {
        window.planningHubShowGallery();
    }
    // 切换子页签后广播 resize 确保图表和表格自适应
    try { window.dispatchEvent(new Event('resize')); } catch (_) {}
}

window.switchTab = switchTab;
window.switchSubTab = switchSubTab;
window.teardownSubTab = teardownSubTab;

window.STUDIO_FOCUS = null;
function applyStudioFocus(focus) {
    if (!focus || !focus.target_tab) return;
    window.STUDIO_FOCUS = focus;
    try { sessionStorage.setItem('agri_studio_focus', JSON.stringify(focus)); } catch (e) {}
    switchTab(focus.target_tab).then(() => {
        setTimeout(() => highlightStudioFocus(focus), 500);
    }).catch(() => highlightStudioFocus(focus));
}
function highlightStudioFocus(focus) {
    const jobId = focus && (focus.target_id || focus.job_id);
    if (!jobId) return;
    const sel = `[data-job-id="${CSS.escape(String(jobId))}"] , [data-task-id="${CSS.escape(String(jobId))}"] , [data-review-id="${CSS.escape(String(jobId))}"]`;
    const el = document.querySelector(sel);
    if (!el) return;
    el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    el.style.outline = '2px solid #f59e0b';
    el.style.outlineOffset = '4px';
}
window.applyStudioFocus = applyStudioFocus;
window.highlightStudioFocus = highlightStudioFocus;

// --- 工具函数 ---
function safeStorage(action, key, value) {
    try {
        if (action === 'get') return localStorage.getItem(key);
        if (action === 'set') localStorage.setItem(key, value);
        return true;
    } catch (err) { return null; }
}

// 安全的文本复制函数 (带 HTTP 降级手动复制提示)
function copyText(textOrId, btn) {
    let text = textOrId;
    if (typeof textOrId === 'string') {
        const el = document.getElementById(textOrId);
        if (el) {
            text = el.value || el.innerText || el.textContent;
        }
    } else if (textOrId instanceof HTMLElement) {
        text = textOrId.value || textOrId.innerText || textOrId.textContent;
    }
    
    // 如果传入的是 DOM 元素且有子元素包含 innerText，或者传入的文本存在
    text = (text || '').trim();

    const updateBtn = () => {
        if (btn) {
            const oldText = btn.innerText;
            btn.innerText = '✅ 已复制！';
            btn.style.background = '#059669';
            btn.style.color = '#ffffff';
            setTimeout(() => {
                btn.innerText = oldText;
                btn.style.background = '#10b981';
                btn.style.color = '#064e3b';
            }, 1800);
        } else if (typeof showToast === 'function') {
            showToast('复制成功');
        }
    };

    if (!navigator.clipboard || !navigator.clipboard.writeText) {
        fallbackCopyText(text, btn, updateBtn);
        return;
    }

    navigator.clipboard.writeText(text).then(() => {
        updateBtn();
    }).catch(err => {
        console.warn('Clipboard API block, fallback used.', err);
        fallbackCopyText(text, btn, updateBtn);
    });
}

function fallbackCopyText(text, btn, onDone) {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    document.body.appendChild(textarea);
    textarea.select();
    try {
        document.execCommand('copy');
        if (typeof onDone === 'function') {
            onDone();
        } else if (btn) {
            const oldText = btn.innerText;
            btn.innerText = '✅ 已复制！';
            setTimeout(() => btn.innerText = oldText, 1800);
        } else {
            showToast('复制成功');
        }
    } catch (err) {
        console.error('Fallback copy failed', err);
        if (typeof showToast === 'function') {
            showToast('复制失败，请手动选取', 'error');
        }
    } finally {
        document.body.removeChild(textarea);
    }
}

// --- 重置专属缓存 ---
async function resetUI() {
    if (await confirm('确定要重置界面吗？这将只清理当前页签的工作台会话。')) {
        localStorage.removeItem('agri_studio_tab');
        location.reload();
    }
}

function setStep(n) {
    CURRENT_STEP = n;
    ['s1', 's2', 's3'].forEach((id, i) => {
        const el = document.getElementById(id);
        if (!el) return;
        el.className = 'step ' + (i + 1 < n ? 'done' : (i + 1 === n ? 'active' : 'locked'));
    });
}

// 安全的日志打印，转义 HTML
function addLog(msg, type = 'info') {
    const logBox = document.getElementById('logPanel');
    if (!logBox) return;
    logBox.style.display = 'block';
    const line = document.createElement('div');
    line.className = 'log-line ' + type;
    const ts = new Date().toLocaleTimeString();
    
    // 使用 TextContent 安全赋值，避开 innerHTML XSS 风险
    const timeSpan = document.createElement('span');
    timeSpan.className = 'time';
    timeSpan.textContent = `[${ts}]`;
    
    const msgSpan = document.createElement('span');
    msgSpan.className = 'msg';
    msgSpan.textContent = msg;
    
    line.appendChild(timeSpan);
    line.appendChild(msgSpan);
    
    logBox.appendChild(line);
    logBox.scrollTop = logBox.scrollHeight;
}

// --- 公共渲染器 ---
function renderPrompts(prompts) {
    const list = document.getElementById('promptsList');
    if (!list) return;
    safeSetHTML(list, ''); // 清空
    
    const items = Array.isArray(prompts) ? prompts : [];
    items.forEach((p, i) => {
        const card = document.createElement('div');
        card.className = 'prompt-card';
        card.style.cssText = 'display:flex; gap:10px; align-items:center; margin-bottom:8px';
        
        const num = document.createElement('span');
        num.className = 'num';
        num.style.minWidth = '20px';
        num.textContent = `${i + 1}.`;
        
        const input = document.createElement('input');
        input.type = 'text';
        input.id = `p_${i}`;
        input.value = p;
        input.style.flex = '1';
        input.addEventListener('change', (e) => {
            if (JOB.prompts) JOB.prompts[i] = e.target.value;
        });
        
        const btn = document.createElement('button');
        btn.className = 'btn btn-secondary';
        btn.style.cssText = 'padding:6px 12px; font-size:12px; white-space:nowrap; border-radius:8px';
        btn.textContent = '📋 复制';
        btn.onclick = () => copyPrompt(i, btn);
        
        card.appendChild(num);
        card.appendChild(input);
        card.appendChild(btn);
        
        list.appendChild(card);
    });
    
    if (document.getElementById('promptsArea')) {
        document.getElementById('promptsArea').style.display = 'block';
    }
}

function copyPrompt(i, btn) {
    const el = document.getElementById('p_' + i);
    if (!el) return;
    const text = el.value;
    copyText(text + IMG_SPEC, btn);
}

async function mediaUrlFromPath(path, kind = 'preview') {
    if (!path) return '';
    if (String(path).startsWith('/media/') || String(path).startsWith('/static/') || /^https?:\/\//.test(String(path))) return path;
    const res = await api('register_media_path', { path, kind });
    if (res && res.success && res.url) return res.url;
    throw new Error(res?.error || '媒体注册失败');
}

function renderPreviewGrid(images) {
    console.log("[Debug] renderPreviewGrid called with:", images);
    const grid = document.getElementById('imageGrid');
    if (!grid) return;
    safeSetHTML(grid, ''); // 清空
    
    if (!images || !Array.isArray(images) || images.length === 0) {
        console.warn("[Warn] images is not a valid array:", images);
        const emptyDiv = document.createElement('div');
        emptyDiv.className = 'status info';
        emptyDiv.textContent = '暂无素材图片';
        grid.appendChild(emptyDiv);
        return;
    }
    
    images.forEach(path => {
        if (!path) return;
        const isVideo = /\.(mp4|mov|avi|mkv|m4v)$/i.test(path);
        const div = document.createElement('div');
        div.className = 'img-item';
        
        if (isVideo) {
            const video = document.createElement('video');
            mediaUrlFromPath(path, 'preview_video').then(url => { video.src = url; }).catch(() => { div.textContent = '媒体注册失败'; });
            video.controls = true;
            video.muted = true;
            video.playsInline = true;
            video.style.cssText = 'width:100%;height:100%;object-fit:cover;border-radius:8px';
            div.appendChild(video);
        } else {
            const img = document.createElement('img');
            mediaUrlFromPath(path, 'preview_image').then(url => { img.src = url; }).catch(() => { div.textContent = '媒体注册失败'; });
            img.style.cssText = 'width:100%;aspect-ratio:9/16;object-fit:cover;border-radius:10px;border:2px solid var(--border)';
            div.appendChild(img);
        }
        grid.appendChild(div);
    });
}

let logEventSources = {};

function startLogStream(type, consoleElementId, isHtml = false, formatFn = null) {
    if (logEventSources[type]) {
        logEventSources[type].close();
    }
    const source = new EventSource(`/api/stream_logs?type=${encodeURIComponent(type)}&_token=${encodeURIComponent(getStudioWriteToken())}`);
    logEventSources[type] = source;
    
    source.onmessage = function(event) {
        try {
            const data = JSON.parse(event.data);
            const logs = data.logs;
            const el = document.getElementById(consoleElementId);
            if (!el || !logs) return;
            
            // 检测滚动条位置
            const nearBottom = el.scrollHeight - el.scrollTop <= el.clientHeight + 50;
            
            if (formatFn) {
                formatFn(el, logs);
            } else if (isHtml) {
                safeSetHTML(el, logs.split('\n').map(l => '<div>' + escapeHtml(l) + '</div>').join(''));
            } else {
                el.textContent = logs;
            }
            
            if (nearBottom) {
                el.scrollTop = el.scrollHeight;
            }
        } catch (e) {
            console.error('SSE parsing error', e);
        }
    };
    
    source.onerror = function() {
        console.warn(`SSE stream for ${type} failed, reconnecting...`);
    };
}

function stopLogStream(type) {
    if (logEventSources[type]) {
        try {
            logEventSources[type].close();
        } catch (e) {
            console.warn(`关闭 SSE 流 ${type} 异常:`, e);
        }
        delete logEventSources[type];
    }
}
window.stopLogStream = stopLogStream;

// --- 初始化 ---
window.onerror = function(m, u, l, c, e) {
    console.error('[JS ERROR] ' + m + ' at ' + u + ':' + l);
    return false;
};

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initTabs);
} else {
    initTabs();
}

window.initLaborBudgetTab = async function() {
    console.log('[Labor Budget] Core.js calling initLaborBudgetTab...');
    if (typeof window.initLaborBudgetApp === 'function') {
        window.initLaborBudgetApp();
    }
};
