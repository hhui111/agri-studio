// 💰 老程·造价管理（Cost Management Manager）
// 用于工程算量、清单定额组价与合同结算测算

const LABOR_BUDGET_CONFIG = {
    id: 'labor-budget-manager',
    label: '💰 老程·造价管理（LB）',
    url: '/static/html/tabs/labor_budget_manager.html?v=' + Date.now(),
    initName: 'initLaborBudgetTab'
};

TABS_CONFIG.push(LABOR_BUDGET_CONFIG);

window.initLaborBudgetTab = async function() {
    console.log('[Labor Budget] 初始化老程专区...');
    if (typeof showToast === 'function') {
        showToast('老程·造价数据底座加载中...', 'info');
    }
    // TODO: Initial API calls to load quota tree and default dashboard data
    const container = document.getElementById('lb-search-input');
    if(container) {
        container.focus();
    }
};
